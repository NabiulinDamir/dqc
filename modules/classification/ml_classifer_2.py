import itertools
import time
from typing import Any, Dict, List, Optional
from sklearn.metrics import (
    accuracy_score, classification_report, precision_recall_fscore_support,
)
from sklearn.utils.class_weight import compute_class_weight
import os
import json
import torch
import torch.nn as nn
import numpy as np

from utils.Document import (
    DocumentBlock,
    Document,
    BlockParsedType,
    BlockClassificationResult
)
from utils.BlockClassificationResult import BlockClassifiedType
from modules.blocks.labels import annotate_starts

# вес слагаемого за флаг «начало блока» в общей функции потерь.
# Поднят с 0.5 до 1.0: при 0.5 голова «начало» недобирала recall на
# переходах «список -> абзац» и модель глотала абзацы в пункты списка.
START_WEIGHT = 1.0
# порог вероятности, при котором блок считается началом
START_THRESHOLD = 0.5
# файл с правилоориентированными метками «начало блока» для обучающего
# корпуса (формируется скриптом make_start_labels.py). Если он есть —
# обучение берёт метки оттуда, иначе считает по правилу на лету.
START_LABELS_PATH = "data/train/start_labels.json"

# ============================================================
# region MlClassifier
# ============================================================

class MlClassifier():

    def __init__(self):
        self.model = None
        self.encoder = None
        self.path_classifer = "modules/classification/model/bilstm_model.pth"
        self.path_scalers = self.path_classifer.replace('.pth', '_scalers.json')

        # Статистика скалярных признаков, посчитанная на обучающем корпусе.
        # На инференсе обязана применяться та же, что и при обучении,
        # иначе признаки уезжают относительно весов сети.
        self.scalars_mean = None
        self.scalars_std = None

        # Устройство (GPU/CPU), которое мы передадим в BiLSTM
        self.device = torch.device("cuda" if torch.cuda.is_available() else "cpu")

    def _start_labels_for(self, doc: "Document") -> Dict[int, int]:
        """Метки «начало блока» для документа: {id span-а: 0/1}.

        Приоритет — файл датасета start_labels.json (правилоориентированные
        метки, проставленные скриптом make_start_labels.py). Если файла нет
        или документа в нём нет — метки считаются правилом на лету.
        """
        if os.path.exists(START_LABELS_PATH):
            try:
                with open(START_LABELS_PATH, "r", encoding="utf-8") as handle:
                    stored = json.load(handle)
                doc_labels = stored.get(doc.name)
                if doc_labels:
                    return {int(key): int(value) for key, value in doc_labels.items()}
            except (OSError, ValueError, TypeError):
                pass
        return annotate_starts(doc.blocks)
    



    def train(self, docs: List[Document]) -> None:
        # 1. Собираем все валидные блоки для определения размерности
        sample_block = None
        for doc in docs:
            for block in doc.blocks:
                if self._is_labeled_text(block):
                    sample_block = block
                    break
            if sample_block:
                break

        if not sample_block:
            print("ОШИБКА: Нет размеченных данных для обучения")
            return

        num_scalar_features = len(sample_block.normalized_data.to_vector())
        num_classes = len(BlockClassifiedType)

        # 2. Создаем энкодер и модель
        self.encoder = CharCNNEncoder().to(self.device)
        self.model = BiLSTM(
            num_classes=num_classes, 
            scalars_dim=num_scalar_features
        ).to(self.device)

        print(f"Инициализация: Скаляров: {num_scalar_features}, Классов: {num_classes}")

        # 3. Подготавливаем данные
        docs_data = []
        docs_labels = []

        # Блоки с разметкой собираем один раз: по ним же считается и
        # глобальная нормировка скалярных признаков (вместо per-document).
        labeled_docs = [
            [b for b in doc.blocks if self._is_labeled_text(b)] for doc in docs
        ]
        self._fit_scalers([b for blocks in labeled_docs for b in blocks])

        docs_starts = []
        for doc, valid_blocks in zip(docs, labeled_docs):
            if not valid_blocks:
                continue

            # Получаем тензоры [1, S, C], [1, S, C], [1, S, K]
            char_ids, char_mask, scalars = self._prepare_tensors(valid_blocks)

            # Метки [S]
            labels = torch.tensor(
                [BlockClassifiedType.index(b.classification_result.type) for b in valid_blocks],
                dtype=torch.long
            )

            # Метки «начало блока»: из датасета, иначе по правилу на лету
            starts_map = self._start_labels_for(doc)
            start_labels = torch.tensor(
                [float(starts_map.get(b.id, 0)) for b in valid_blocks],
                dtype=torch.float32
            )

            docs_data.append((char_ids, char_mask, scalars))
            docs_labels.append(labels)
            docs_starts.append(start_labels)

        if not docs_data:
            print("ОШИБКА: После фильтрации не осталось данных")
            return

        # Автоматическое распределение весов
        all_labels = [
            BlockClassifiedType.index(b.classification_result.type)
            for blocks in labeled_docs for b in blocks
        ]

        # 2. Считаем веса автоматически
        # 'balanced' означает: n_samples / (n_classes * np.bincount(y))
        unique_classes = np.unique(all_labels)
        computed_weights = compute_class_weight(
            class_weight='balanced', 
            classes=unique_classes, 
            y=all_labels
        )

        # 3. Создаем тензор под все 14 классов (вдруг какого-то не было в выборке)
        weights_tensor = torch.ones(len(BlockClassifiedType), dtype=torch.float32)
        for cls_idx, weight in zip(unique_classes, computed_weights):
            weights_tensor[cls_idx] = weight

        print("\n=== ВЕСА КЛАССОВ ===")
        for cls in BlockClassifiedType:
            idx = BlockClassifiedType.index(cls)
            weight = weights_tensor[idx].item() # .item() достает обычное число из тензора
            print(f"{cls.name:20} : {weight:.4f}")
        print("====================\n")

        # 4. Передаем в модель
        self.model.fit(docs_data, docs_labels, start_labels=docs_starts,
                       epochs=100, lr=0.001, class_weights=weights_tensor)

        # 5. Сохранение
        self._save_model()



    def classify(self, blocks: List[DocumentBlock]) -> List[DocumentBlock]:
        if self.model is None:
            self._load_model()

        # Отбираем только текстовые блоки для классификации
        valid_blocks = [b for b in blocks if b.parsed_type == BlockParsedType.TEXT]
        if not valid_blocks:
            return blocks

        # Подготовка тензоров
        char_ids, char_mask, scalars = self._prepare_tensors(valid_blocks)

        # Предсказание: вероятности класса и флаг «начало блока»
        probabilities, start_probabilities = self.model.predict(
            char_ids, char_mask, scalars, return_proba=True)
        predictions = probabilities.argmax(axis=1)

        # Записываем результаты обратно
        for block, pred_idx, probs, start_prob in zip(
                valid_blocks, predictions, probabilities, start_probabilities):
            block.classification_result = BlockClassificationResult(
                type=BlockClassifiedType.from_index(int(pred_idx)),
                confidence=float(probs[int(pred_idx)]),
                is_start=int(start_prob >= START_THRESHOLD)
            )


        return blocks
        

    def test(self, docs: List[Document]) -> None:
        if self.model is None:
            self._load_model()

        all_true = []
        all_pred = []
        start_true = []
        start_pred = []
        start_time = time.time()

        for doc in docs:
            valid_blocks = [b for b in doc.blocks if self._is_labeled_text(b)]
            if not valid_blocks:
                continue

            char_ids, char_mask, scalars = self._prepare_tensors(valid_blocks)
            preds, start_preds = self.model.predict(char_ids, char_mask, scalars)

            trues = [BlockClassifiedType.index(b.classification_result.type) for b in valid_blocks]
            starts_map = self._start_labels_for(doc)
            starts_truth = [int(starts_map.get(b.id, 0)) for b in valid_blocks]

            all_true.extend(trues)
            all_pred.extend(preds)
            start_true.extend(starts_truth)
            start_pred.extend(start_preds)

        if not all_true:
            print("ОШИБКА: Нет данных для теста")
            return

        acc = accuracy_score(all_true, all_pred)

        # Флаг «начало блока» сильно несбалансирован: большинство span-ов —
        # продолжения, а не начала. Поэтому «голая» accuracy бессмысленна:
        # модель, отвечающая «не начало» на всё, получает высокую оценку при
        # нулевом Recall. Поэтому выводим precision/recall/F1 по положительному
        # классу и долю начал в разметке.
        if start_true:
            start_p, start_r, start_f1, _ = precision_recall_fscore_support(
                start_true, start_pred, average="binary", zero_division=0)
            start_acc = accuracy_score(start_true, start_pred)
            start_share = sum(start_true) / len(start_true)
        else:
            start_p = start_r = start_f1 = start_acc = 0.0
            start_share = 0.0

        print(f"\n{'=' * 40}")
        print(f"Документов: {len(docs)} | Блоков: {len(all_true)}")
        print(f"Accuracy: {acc:.2%} | Время: {time.time() - start_time:.2f} с")
        print(f"Флаг «начало блока»: доля начал {start_share:.1%}")
        print(f"  accuracy {start_acc:.2%} | precision {start_p:.2%} | "
              f"recall {start_r:.2%} | F1 {start_f1:.2%}")
        print(f"{'=' * 40}")
        print(classification_report(
            all_true, all_pred,
            labels=list(range(len(BlockClassifiedType))),
            target_names=[t.name for t in BlockClassifiedType],
            zero_division=0
        ))


    def _prepare_tensors(self, blocks: List[DocumentBlock]):
        """Превращает список блоков в 3 тензора с batch-размерностью [1, S, ...]"""
        # 1. Тексты -> Char-IDs и маска
        texts = [self._extracted_block_text(b) for b in blocks]
        char_ids, char_mask = self.encoder.encode_batch(texts, device=self.device)
        
        # 2. Скаляры -> нормировка (той же статистикой, что и на обучении)
        scalars = np.array([b.normalized_data.to_vector() for b in blocks], dtype=np.float32)
        if self.scalars_mean is not None and self.scalars_std is not None:
            mean, std = self.scalars_mean, self.scalars_std
        else:
            # Совместимость со старыми моделями, для которых статистика не сохранялась
            mean = scalars.mean(axis=0, keepdims=True)
            std = scalars.std(axis=0, keepdims=True) + 1e-8
        scalars_tensor = torch.tensor((scalars - mean) / std, dtype=torch.float32, device=self.device)
        
        # 3. Добавляем batch-измерение (unsqueeze)
        return (
            char_ids.unsqueeze(0),
            char_mask.unsqueeze(0),
            scalars_tensor.unsqueeze(0)
        )

    @staticmethod
    def _is_labeled_text(block: DocumentBlock) -> bool:
        """Текстовый блок с известной разметкой — годится для обучения/теста."""
        result = block.classification_result
        return bool(
            result is not None
            and result.type is not None
            and block.parsed_type == BlockParsedType.TEXT
            and block.normalized_data is not None
        )

    def _fit_scalers(self, blocks: List[DocumentBlock]) -> None:
        """Среднее и дисперсия скалярных признаков по всему обучающему корпусу."""
        if not blocks:
            return
        scalars = np.array([b.normalized_data.to_vector() for b in blocks], dtype=np.float32)
        self.scalars_mean = scalars.mean(axis=0, keepdims=True)
        self.scalars_std = scalars.std(axis=0, keepdims=True) + 1e-8

    def _save_model(self):
        self.model.save(self.path_classifer)
        self._save_scalers()

    def _save_scalers(self) -> None:
        if self.scalars_mean is None:
            return
        os.makedirs(os.path.dirname(self.path_scalers), exist_ok=True)
        with open(self.path_scalers, 'w', encoding='utf-8') as f:
            json.dump(
                {
                    "mean": np.asarray(self.scalars_mean).tolist(),
                    "std": np.asarray(self.scalars_std).tolist(),
                },
                f,
            )

    def _load_scalers(self) -> None:
        if not os.path.exists(self.path_scalers):
            return
        with open(self.path_scalers, 'r', encoding='utf-8') as f:
            data = json.load(f)
        self.scalars_mean = np.array(data["mean"], dtype=np.float32)
        self.scalars_std = np.array(data["std"], dtype=np.float32)

    def _load_model(self):
        self.model = BiLSTM.load(path=self.path_classifer, device=self.device)
        self.encoder = self.model.char_encoder
        self._load_scalers()

    def _extracted_block_text(self, block: DocumentBlock) -> str:
        return getattr(block.parsed_data.data, "text", "") or ""
# ============================================================
# region BiLSTM
# ============================================================


class BiLSTM(nn.Module):
    def __init__(
        self,
        num_classes: int,
        scalars_dim: int,
        hidden_dim: int = 64,
        dropout: float = 0.3,
    ):
        super().__init__()
        self.hidden_dim = hidden_dim
        self.dropout_p = dropout
        self.num_classes = num_classes
        self.scalars_dim = scalars_dim

        self.char_encoder = CharCNNEncoder()
        input_dim = self.char_encoder.out_dim + scalars_dim

        self.proj = nn.Linear(input_dim, hidden_dim)
        self.lstm = nn.LSTM(hidden_dim, hidden_dim, batch_first=True, bidirectional=True)
        self.fc = nn.Linear(hidden_dim * 2, num_classes)
        # второй выход: флаг «начало блока»; обучается совместно с классом
        self.fc_start = nn.Linear(hidden_dim * 2, 1)
        self.dropout = nn.Dropout(dropout)

        self.device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
        self.to(self.device)

    def forward(
        self,
        char_ids: torch.Tensor,      # [B, S, C]
        char_mask: torch.Tensor,     # [B, S, C]
        scalars: torch.Tensor,       # [B, S, K]
    ) -> torch.Tensor:
        B, S, C = char_ids.shape

        # 1. Разворачиваем [B, S, C] -> [B*S, C], чтобы прогнать char_encoder
        flat_ids = char_ids.view(B * S, C)
        flat_mask = char_mask.view(B * S, C)

        # 2. Char-CNN: [B*S, C] -> [B*S, char_out_dim]
        text_vecs = self.char_encoder(flat_ids, flat_mask)

        # 3. Сворачиваем обратно: [B*S, char_out_dim] -> [B, S, char_out_dim]
        text_vecs = text_vecs.view(B, S, -1)

        # 4. Склеиваем с скалярами: [B, S, char_out_dim + K]
        x = torch.cat([text_vecs, scalars], dim=-1)

        # 5. BiLSTM по блокам
        x = torch.relu(self.proj(x))       # [B, S, hidden_dim]
        x = self.dropout(x)
        out, _ = self.lstm(x)              # [B, S, hidden_dim*2]
        out = self.dropout(out)
        return self.fc(out), self.fc_start(out)   # [B, S, C], [B, S, 1]

    def fit(
        self,
        documents: list,          # List[(char_ids, char_mask, scalars)] — по тензору-кортежу на документ
        labels: list,             # List[torch.Tensor] — по [S] на документ
        start_labels: list = None,  # List[torch.Tensor] — флаг «начало» по [S]
        epochs: int = 30,
        lr: float = 1e-3,
        log_every: int = 5,
        class_weights = None
    ):
        self.train()                                  # включает dropout
        optimizer = torch.optim.AdamW(self.parameters(), lr=lr)
        criterion = nn.CrossEntropyLoss(weight=class_weights)
        start_criterion = nn.BCEWithLogitsLoss()

        history = []

        for epoch in range(1, epochs + 1):
            epoch_loss = 0.0
            n_docs = 0

            start_iter = (zip(documents, labels, start_labels)
                          if start_labels is not None
                          else zip(documents, labels, itertools.repeat(None)))
            for (char_ids, char_mask, scalars), y, start_y in start_iter:
                # переносим на устройство
                char_ids = char_ids.to(self.device)
                char_mask = char_mask.to(self.device)
                scalars  = scalars.to(self.device)
                y        = y.to(self.device)
                start_y  = None if start_y is None else start_y.to(self.device)

                # прямой проход
                optimizer.zero_grad()
                logits, start_logits = self(char_ids, char_mask, scalars)
                loss = criterion(
                    logits.view(-1, self.num_classes),              # [S, C]
                    y.view(-1),                                     # [S]
                )
                if start_y is not None:
                    loss = loss + START_WEIGHT * start_criterion(
                        start_logits.view(-1), start_y.view(-1))

                # обратный проход
                loss.backward()
                optimizer.step()

                epoch_loss += loss.item()
                n_docs += 1

            avg = epoch_loss / max(n_docs, 1)
            history.append(avg)
            if epoch == 1 or epoch % log_every == 0:
                print(f"[BiLSTM] epoch {epoch:>3}/{epochs} | loss={avg:.4f}")

        self.eval()                                   # выключает dropout
        return history

    @torch.no_grad()
    def predict(self, char_ids, char_mask, scalars, return_proba=False):
        self.eval()  # выключаем dropout
        
        # Переносим на устройство
        char_ids = char_ids.to(self.device)
        char_mask = char_mask.to(self.device)
        scalars = scalars.to(self.device)

        # Прямой проход: логиты класса и логиты флага «начало блока»
        logits, start_logits = self(char_ids, char_mask, scalars)

        # Убираем batch-измерение (оно равно 1)
        logits = logits.squeeze(0)              # [S, num_classes]
        start_logits = start_logits.squeeze(0)  # [S, 1]

        if return_proba:
            probabilities = torch.softmax(logits, dim=1).cpu().numpy()
            start_probabilities = torch.sigmoid(start_logits).cpu().numpy().ravel()
            return probabilities, start_probabilities

        return (torch.argmax(logits, dim=1).cpu().numpy(),
                (start_logits > 0).cpu().numpy().astype(int).ravel())

    def save(self, path: str):
        """Сохраняет веса модели и конфигурацию в один файл."""
        os.makedirs(os.path.dirname(path), exist_ok=True)
        
        # 1. Сохраняем веса (state_dict) самого BiLSTM (включая char_encoder!)
        torch.save(self.state_dict(), path)
        
        # 2. Сохраняем гиперпараметры рядом в JSON
        config_path = path.replace('.pth', '_config.json')
        config = {
            "num_classes": self.num_classes,
            "scalars_dim": self.scalars_dim,
            "hidden_dim": self.hidden_dim,
            "dropout_p": self.dropout_p,
        }
        with open(config_path, 'w', encoding='utf-8') as f:
            json.dump(config, f, indent=4)

    @classmethod
    def load(cls, path: str, device=None) -> "BiLSTM":
        """Загружает модель из файла и конфигурации."""
        config_path = path.replace('.pth', '_config.json')
        
        if not os.path.exists(config_path):
            raise FileNotFoundError(f"Не найден конфиг модели: {config_path}")
            
        # 1. Читаем гиперпараметры
        with open(config_path, 'r', encoding='utf-8') as f:
            config = json.load(f)
            
        # 2. Создаем "пустой" скелет модели с нужными размерами
        model = cls(
            num_classes=config["num_classes"],
            scalars_dim=config["scalars_dim"],
            hidden_dim=config["hidden_dim"],
            dropout=config["dropout_p"]
        )
        
        # 3. Переносим на нужное устройство (если передано)
        if device is not None:
            model.device = device
            model.to(device)
            
        # 4. Загружаем веса
        state_dict = torch.load(path, map_location=model.device)
        model.load_state_dict(state_dict)
        
        # 5. Переводим в режим предсказания
        model.eval()
        return model

# ============================================================
# region CharCNNEncoder
# ============================================================


class CharCNNEncoder(nn.Module):
    """
    Кодирует текст блока в плотный вектор через Char-CNN.

    Вход:  байтовые id символов [N, C] + маска [N, C]
    Выход: [N, out_dim]
    """

    def __init__(
        self,
        # 160 байт UTF-8 ~= 80 кириллическим символам (вход кодируется побайтово)
        max_chars: int = 160,
        char_emb_dim: int = 32,
        out_dim: int = 128,
        kernel_sizes: tuple = (3, 5, 7),
        dropout: float = 0.2,
    ):
        super().__init__()
        self.max_chars = max_chars
        self.out_dim = out_dim
        self.char_emb_dim = char_emb_dim
        self.kernel_sizes = kernel_sizes

        # байтовый словарь: 0 = PAD, 1..255 = байты
        self.char_emb = nn.Embedding(256, char_emb_dim, padding_idx=0)

        # по одной свёртке на каждое ядро
        per_kernel = out_dim // len(kernel_sizes)
        self.convs = nn.ModuleList([
            nn.Conv1d(char_emb_dim, per_kernel, kernel_size=k, padding=k // 2)
            for k in kernel_sizes
        ])
        # добиваем размерность, если out_dim не делится нацело
        self._pad_dim = out_dim - per_kernel * len(kernel_sizes)
        self.dropout = nn.Dropout(dropout)

    # ---------- кодирование текста в id ----------
    @staticmethod
    def encode_text(text: str, max_chars: int = 160):
        """Возвращает (ids, mask) длиной max_chars.

        Текст кодируется побайтово в UTF-8: id 0 зарезервирован под PAD,
        байты текста дают id 1..255. Прежний вариант min(ord(c), 255)
        схлопывал все кириллические символы (U+0400..U+04FF) в один id 255,
        из-за чего текстовая ветка не различала русские слова.
        """
        text = str(text) if text else ""
        raw = [b for b in text.encode("utf-8", errors="ignore") if b != 0][:max_chars]
        ids = raw + [0] * (max_chars - len(raw))
        mask = [1] * len(raw) + [0] * (max_chars - len(raw))
        return ids, mask

    def encode_batch(self, texts: list, device=None):
        """Список строк → (ids [N, C], mask [N, C])."""
        ids, masks = [], []
        for t in texts:
            i, m = self.encode_text(t, self.max_chars)
            ids.append(i)
            masks.append(m)
        ids_t = torch.tensor(ids, dtype=torch.long)
        mask_t = torch.tensor(masks, dtype=torch.bool)
        if device is not None:
            ids_t, mask_t = ids_t.to(device), mask_t.to(device)
        return ids_t, mask_t

    # ---------- forward ----------
    def forward(self, char_ids: torch.Tensor, char_mask: torch.Tensor = None):
        """
        char_ids:  [N, C]
        char_mask: [N, C] (True = реальный символ)
        return:    [N, out_dim]
        """
        x = self.char_emb(char_ids)                  # [N, C, E]
        x = x.transpose(1, 2)                        # [N, E, C]

        outs = []
        for conv in self.convs:
            h = torch.relu(conv(x))                  # [N, K, C]
            if char_mask is not None:
                m = char_mask.unsqueeze(1)           # [N, 1, C]
                h = h.masked_fill(~m, -1e9)          # padding → -inf перед max
            h = h.max(dim=2).values                  # [N, K]
            outs.append(h)

        vec = torch.cat(outs, dim=-1)                # [N, K_total]
        if self._pad_dim > 0:
            pad = torch.zeros(vec.size(0), self._pad_dim, device=vec.device)
            vec = torch.cat([vec, pad], dim=-1)      # [N, out_dim]
        return self.dropout(vec)