"""Дописывает в существующий DOCX приложения В, Г и Д.

Файл редактировался вручную в Word, поэтому перегенерация из build_kursach.py
недопустима: она затёрла бы правки. Здесь документ открывается, к нему
добавляются новые разделы, остальное содержимое не трогается.

Листинги приведены по реальному коду проекта, а не по пересказу.
"""
from pathlib import Path

from docx import Document

from build_kursach import (
    bullets,
    caption,
    formula,
    heading,
    listing,
    numbered,
    page_break,
    paragraph,
    table,
)

OUT = Path('Курсовая_метод_классификации.docx')

ALGO_PARSE = [
    'Вход:  путь к PDF-документу P',
    'Выход: упорядоченный список блоков B = [b1, b2, ..., bn]',
    '',
    '1   doc <- открыть(P)',
    '2   B <- пустой список',
    '3   для каждой страницы p документа doc:',
    '4       S <- извлечь текстовые фрагменты (span) страницы p',
    '5       для каждого фрагмента s из S:',
    '6           t <- нормализовать текст(s)   // NBSP -> обычные пробелы',
    '7           если t пуст — пропустить фрагмент',
    '8           b <- создать блок (текст t, типографика, геометрия, страница)',
    '9           b.признаки <- вычислить признаковое описание (см. В.3)',
    '10          B <- B объединить с {b}',
    '11      I <- извлечь изображения страницы p; для каждого — блок IMAGE',
    '12      T <- выделить таблицы страницы p (см. В.2); для каждой таблицы —',
    '           блок TABLE и блоки TABLE_CELL его ячеек',
    '13      L <- сгруппировать блоки страницы в строки по близости',
    '           вертикальных центров (допуск 2,5 пункта)',
    '14      внутри строки отсортировать блоки по горизонтальной координате',
    '15      упорядочить строки в порядке чтения',
    '16      присвоить блокам идентификаторы в порядке чтения',
    '17  вернуть B',
]

ALGO_TABLES = [
    'Вход:  страница p, список блоков страницы B',
    'Выход: список таблиц T с описанием ячеек',
    '',
    '1   T <- найти таблицы по прорисованным границам (стратегия "lines")',
    '2   для каждой таблицы t из T:',
    '3       сетка <- физический массив ячеек t',
    '4       для каждой логической позиции (r, c) сетки:',
    '5           выбрать прямоугольник с максимальной площадью пересечения',
    '           с ожидаемой позицией (r, c)',
    '6       сгруппировать позиции по выбранному прямоугольнику:',
    '           позиции одной группы образуют объединённую ячейку',
    '           row = (min r, max r),  col = (min c, max c)',
    '7       для каждой группы:',
    '8           текст <- строки текста внутри прямоугольника ячейки',
    '           типографика <- доминирующий шрифт, кегль и цвет',
    '           создать блок TABLE_CELL и запись ячейки (row, col, геометрия)',
    '9       удалить из B блоки, центр которых попадает в прямоугольник t',
    '10  T <- T объединить с таблицами без рамок (алгоритм В.2.1)',
]

ALGO_TABLES_NO_GRID = [
    'Алгоритм В.2.1. Выделение таблицы без рамок',
    '',
    '1   кандидаты <- блоки TEXT, не попавшие в таблицы с границами',
    '2   сгруппировать кандидатов в строки по близости вертикальных центров',
    '3   строка считается многоколоночной, если между соседними блоками',
    '       есть пустой зазор не менее 18 пунктов',
    '4   найти цепочки подряд идущих многоколоночных строк длиной не менее 3',
    '5   кластеризовать левые границы блоков с допуском 6 пунктов:',
    '       каждый кластер — колонка таблицы',
    '6   отбросить цепочки, в которых колонка заполнена менее чем в 60 %',
    '       строк: непрямоугольная раскладка таблицей не является',
    '7   отбросить цепочки, где первая колонка в половине и более случаев',
    '       содержит маркер списка («1)», «—», «•»): это список, а не таблица',
    '8   для оставшихся цепочек построить блоки TABLE и TABLE_CELL',
]

ALGO_FEATURES = [
    'Вход:  строки страницы, границы текстовой области документа',
    'Выход: значения признаков оформления для каждого блока',
    '',
    '1   оценить по документу границы текстовой области:',
    '       левая  <- 10-й перцентиль левых границ строк',
    '       правая <- 90-й перцентиль правых границ строк',
    '2   для каждой строки вычислить:',
    '       отступ_слева  = (левая_граница - левая) / ширина_области',
    '       отступ_справа = (правая - правая_граница) / ширина_области',
    '       заполнение    = ширина_строки / ширина_области',
    '       смещение      = |центр_строки - центр_области| / ширина_области',
    '3   склеить подряд идущие строки в абзацы:',
    '       строка начинается новый абзац, если предыдущая заполнена',
    '       менее чем на 90 % либо разрыв превышает медианный',
    '4   для каждого абзаца вычислить выравнивание голосованием по строкам,',
    '      кроме последней (листинг В.1)',
    '5   присвоить вычисленные значения блокам строки',
]


def build_appendix_v(doc):
    heading(doc, 'ПРИЛОЖЕНИЕ В', 1)
    paragraph(doc, 'В приложении В приведены алгоритмы конвейера обработки '
                   'документа: разбора документа в последовательность блоков, '
                   'выделения таблиц и вычисления признаков оформления.')

    heading(doc, 'В.1 Алгоритм разбора документа', 2)
    paragraph(doc, 'Алгоритм преобразует PDF-документ в упорядоченный список '
                   'структурных блоков. Нормализация текста выполняется на '
                   'этапе извлечения: неразрывные пробелы, которые Word '
                   'вставляет в библиографических описаниях и после '
                   'сокращений, заменяются обычными, иначе побайтовое '
                   'кодирование перестаёт быть инвариантным к способу набора.')
    listing(doc, ALGO_PARSE)

    heading(doc, 'В.2 Алгоритм выделения таблиц', 2)
    paragraph(doc, 'Таблицы выделяются детерминированно и не передаются в '
                   'задачу классификации: их тип устанавливается по объективной '
                   'разметке. Основная ветвь алгоритма работает с таблицами, '
                   'имеющими прорисованные границы; вторая ветвь покрывает '
                   'таблицы без рамок, которые стандарт не требует оформлять '
                   'сеткой.')
    listing(doc, ALGO_TABLES)
    listing(doc, ALGO_TABLES_NO_GRID)

    heading(doc, 'В.3 Алгоритм вычисления признаков оформления', 2)
    paragraph(doc, 'Границы текстовой области оцениваются по перцентилям, а не '
                   'по медиане: из-за коротких строк (списки, подписи, формулы) '
                   'медиана смещается внутрь блока, и весь текст становится '
                   '«имеющим отступы». Выравнивание определяется на уровне '
                   'абзаца, а не отдельной строки: одиночная строка с абзацным '
                   'отступом геометрически неотличима от строки, прижатой к '
                   'правому краю.')
    listing(doc, ALGO_FEATURES)

    paragraph(doc, 'Фрагмент реализации вычисления выравнивания абзаца '
                   'приведён в листинге В.1. Голосование ведётся по строкам, '
                   'кроме последней: последняя строка абзаца всегда короче '
                   'остальных и по правому краю не ориентирована.')
    caption(doc, 'Листинг В.1 – Вычисление выравнивания абзаца', above=True)
    listing(doc, [
        '@classmethod',
        'def _paragraph_alignment(cls, para, tol):',
        '    """0 - влево, 1 - по центру, 2 - вправо, 3 - по ширине."""',
        '    body = para[:-1] if len(para) > 1 else para',
        '',
        '    left_flush = sum(1 for m in body',
        '                     if m["indent_left"] <= tol) / len(body)',
        '    right_flush = sum(1 for m in body',
        '                      if m["indent_right"] <= tol) / len(body)',
        '',
        '    edge_left = min(m["indent_left"] for m in para)',
        '    edge_right = min(m["indent_right"] for m in para)',
        '    center_offset = sorted(m["center"] for m in para)[len(para) // 2]',
        '',
        '    if left_flush >= 0.6 and right_flush >= 0.6:',
        '        return 3                      # выключено по ширине',
        '    if left_flush >= 0.6:',
        '        return 0                      # по левому краю',
        '    if right_flush >= 0.6 and edge_left > 0.15:',
        '        return 2                      # по правому краю',
        '    if edge_left > 0.03 and edge_right > 0.03 \\',
        '            and center_offset <= 0.03:',
        '        return 1                      # по центру',
        '    return 0',
    ])

    paragraph(doc, 'Нормализация текстового содержания реализована отдельной '
                   'функцией и приведена в листинге В.2.')
    caption(doc, 'Листинг В.2 – Нормализация текста блока', above=True)
    listing(doc, [
        'def _clean_text(text) -> str:',
        '    """Не разрывные пробелы -> обычные.',
        '',
        '    Word вставляет NBSP в библиографиях, «ГОСТ Р 7.0.97», числах',
        '    и после сокращений, а PDF-движки отдают их как U+00A0. Для',
        '    побайтового CharCNN это другие байты (C2 A0 против 20), поэтому',
        '    текстовые признаки одного и того же слова начинают зависеть',
        '    от способа набора.',
        '    """',
        '    if not text:',
        "        return ''",
        "    return str(text).replace('\\xa0', ' ') \\",
        "                    .replace('\\u202f', ' ').strip()",
    ])
    page_break(doc)


ALGO_FORWARD = [
    'Вход:  последовательность блоков D = [b1, b2, ..., bS], параметры модели θ',
    'Выход: вероятности классов P ∈ R^(S×12) для каждого блока',
    '',
    '1   для каждого блока bi из D:',
    '2       ci ← побайтовое представление текста(bi) в кодировке UTF-8,',
    '             длина не более 160 байт, значение 0 — заполнитель',
    '3       mi ← маска реальных символов (1 — символ, 0 — заполнитель)',
    '4       si ← вектор скалярных признаков оформления(bi), размерность 15',
    '5   E ← эмбеддинги символов: E[n, c, e] = Emb[ci[n, c]]',
    '6   для каждого ядра k ∈ {3, 5, 7}:',
    '7       hk ← ReLU(Conv1d_k(E))          // свёртка по позиции символа',
    '8       hk ← маскировка заполнителей значением -1e9 перед пулингом',
    '9       vk ← max по позиции символа       // макс-пулинг по времени',
    '10  v ← конкатенация [v3 ‖ v5 ‖ v7], размерность 128',
    '11  для каждого блока: x ← [v ‖ s], размерность 143',
    '12  h ← ReLU(Wp · x + bp)                 // сжатие до 64 признаков',
    '13  h ← Dropout(h)',
    '14  o ← BiLSTM(h)                          // двунаправленная LSTM',
    '15  o ← Dropout(o)',
    '16  y ← Wo · o + bo                        // логиты по 12 классам',
    '17  P ← softmax(y)',
]

ALGO_TRAIN = [
    'Вход:  размеченные документы D1 … DM, число эпох E, скорость обучения η',
    'Выход: обученные параметры θ и статистика нормализации',
    '',
    '1   собрать все текстовые блоки с известной разметкой',
    '2   вычислить глобальную статистику скалярных признаков:',
    '       μ ← среднее по блокам корпуса,  σ ← стандартное отклонение',
    '3   инициализировать θ: кодировщик текста, проекция, LSTM, классификатор',
    '4   вычислить веса классов по частоте в обучающем корпусе:',
    '       wc = N / (C · Nc)',
    '5   для эпохи e = 1 … E:',
    '6       для каждого документа Dm:',
    '7           подготовить тензоры: байты, маска, нормированные признаки',
    '8           обнулить градиенты',
    '9           logits ← модель(тензоры Dm)',
    '10          L ← CrossEntropy(logits, метки Dm) с весами wc',
    '11          L.backward()',
    '12          θ ← AdamW(θ, L, η)',
    '13      вывести средний loss по эпохе',
    '14  перевести модель в режим предсказания',
    '15  сохранить θ, гиперпараметры и статистику μ, σ',
]

ALGO_CLASSIFY = [
    'Вход:  документ D, обученная модель θ, статистика μ и σ',
    'Выход: тип и достоверность для каждого текстового блока',
    '',
    '1   загрузить θ и статистику μ, σ',
    '2   отобрать блоки, пригодные для классификации:',
    '       тип блока TEXT, признаки вычислены',
    '3   подготовить тензоры: байты текста, маска, нормированные признаки',
    '       нормировка выполняется той же статистикой, что и при обучении',
    '4   logits ← модель(тензоры), P ← softmax(logits)',
    '5   для каждого блока:',
    '       type ← класс с максимальной вероятностью',
    '       confidence ← вероятность выбранного класса',
    '6   записать результат в блок документа',
]

ALGO_TENSORS = [
    'Вход:  список блоков D, статистика нормализации μ и σ',
    'Выход: три тензора размерности [1, S, ...] для подачи в модель',
    '',
    '1   для каждого блока bi из D:',
    '2       (ci, mi) <- побайтовое кодирование текста(bi)   // см. Д.1',
    '3       si <- вектор скалярных признаков(bi), размерность 15',
    '4   собрать матрицу признаков S ∈ R^(S×15)',
    '5   нормировать: Sнорм ← (S - μ) / σ',
    '       μ и σ берутся из сохранённой статистики обучающего корпуса',
    '6   добавить измерения батча и последовательности:',
    '       байты [1, S, C], маска [1, S, C], признаки [1, S, K]',
    '7   вернуть три тензора',
]

ALGO_ENCODER = [
    'Вход:  текст блока b (строка), максимальная длина C = 160 байт',
    'Выход: массив идентификаторов ci и маска mi длиной C',
    '',
    '1   байты ← кодировка UTF-8 от текста(b), с отбрасыванием нулевых байт',
    '2   если длина байт больше C — обрезать до C',
    '3   ci ← байты, дополненные нулями до длины C',
    '4   mi ← 1 для реальных байт, 0 для дополнения',
    '5   вернуть (ci, mi)',
    '',
    'Примечание. Кодирование побайтовое: русский текст в UTF-8 занимает',
    'два байта на символ, поэтому словарь из 256 значений покрывает все',
    'байты без коллизий между алфавитами. Значение 0 зарезервировано под',
    'заполнитель последовательности переменной длины.',
]

LISTING_FORWARD = [
    'def forward(self, char_ids, char_mask, scalars):',
    '    """char_ids: [B, S, C],  char_mask: [B, S, C],',
    '       scalars: [B, S, K]  ->  логиты [B, S, num_classes]."""',
    '    B, S, C = char_ids.shape',
    '',
    '    # разворачиваем последовательность блоков для кодировщика текста',
    '    flat_ids = char_ids.view(B * S, C)',
    '    flat_mask = char_mask.view(B * S, C)',
    '    text_vecs = self.char_encoder(flat_ids, flat_mask)',
    '    text_vecs = text_vecs.view(B, S, -1)',
    '',
    '    # склеиваем текстовое представление с признаками оформления',
    '    x = torch.cat([text_vecs, scalars], dim=-1)',
    '',
    '    x = torch.relu(self.proj(x))        # [B, S, hidden_dim]',
    '    x = self.dropout(x)',
    '    out, _ = self.lstm(x)               # [B, S, hidden_dim * 2]',
    '    out = self.dropout(out)',
    '    return self.fc(out)                 # [B, S, num_classes]',
]

LISTING_TRAIN = [
    'def fit(self, documents, labels, epochs=30, lr=1e-3,',
    '        log_every=5, class_weights=None):',
    '    self.train()                          # включает dropout',
    '    optimizer = torch.optim.AdamW(self.parameters(), lr=lr)',
    '    criterion = nn.CrossEntropyLoss(weight=class_weights)',
    '',
    '    for epoch in range(1, epochs + 1):',
    '        epoch_loss, n_docs = 0.0, 0',
    '',
    '        for (char_ids, char_mask, scalars), y in zip(documents, labels):',
    '            char_ids = char_ids.to(self.device)',
    '            char_mask = char_mask.to(self.device)',
    '            scalars = scalars.to(self.device)',
    '            y = y.to(self.device)',
    '',
    '            optimizer.zero_grad()',
    '            logits = self(char_ids, char_mask, scalars)',
    '            loss = criterion(logits.view(-1, self.num_classes),',
    '                             y.view(-1))',
    '            loss.backward()',
    '            optimizer.step()',
    '',
    '            epoch_loss += loss.item()',
    '            n_docs += 1',
    '',
    '        avg = epoch_loss / max(n_docs, 1)',
    '        if epoch == 1 or epoch % log_every == 0:',
    '            print(f"[BiLSTM] epoch {epoch}/{epochs} | loss={avg:.4f}")',
    '',
    '    self.eval()                           # выключает dropout',
]

LISTING_TENSORS = [
    'def _prepare_tensors(self, blocks):',
    '    """Список блоков -> три тензора с размерностью [1, S, ...]."""',
    '    texts = [self._extracted_block_text(b) for b in blocks]',
    '    char_ids, char_mask = self.encoder.encode_batch(texts,',
    '                                                   device=self.device)',
    '',
    '    # нормировка той же статистикой, что и при обучении',
    '    scalars = np.array([b.normalized_data.to_vector() for b in blocks],',
    '                       dtype=np.float32)',
    '    if self.scalars_mean is not None and self.scalars_std is not None:',
    '        mean, std = self.scalars_mean, self.scalars_std',
    '    else:',
    '        # совместимость со старыми моделями без сохранённой статистики',
    '        mean = scalars.mean(axis=0, keepdims=True)',
    '        std = scalars.std(axis=0, keepdims=True) + 1e-8',
    '',
    '    tensor = torch.tensor((scalars - mean) / std,',
    '                          dtype=torch.float32, device=self.device)',
    '    return (char_ids.unsqueeze(0),',
    '            char_mask.unsqueeze(0),',
    '            tensor.unsqueeze(0))',
    '',
    '',
    'def _fit_scalers(self, blocks):',
    '    """Среднее и отклонение по всему обучающему корпусу."""',
    '    if not blocks:',
    '        return',
    '    scalars = np.array([b.normalized_data.to_vector() for b in blocks],',
    '                       dtype=np.float32)',
    '    self.scalars_mean = scalars.mean(axis=0, keepdims=True)',
    '    self.scalars_std = scalars.std(axis=0, keepdims=True) + 1e-8',
]

LISTING_CLASSIFY = [
    '@torch.no_grad()',
    'def predict(self, char_ids, char_mask, scalars, return_proba=False):',
    '    self.eval()                              # выключает dropout',
    '    char_ids = char_ids.to(self.device)',
    '    char_mask = char_mask.to(self.device)',
    '    scalars = scalars.to(self.device)',
    '',
    '    logits = self(char_ids, char_mask, scalars)   # [1, S, num_classes]',
    '    logits = logits.squeeze(0)                    # [S, num_classes]',
    '',
    '    if return_proba:',
    '        return torch.softmax(logits, dim=1).cpu().numpy()',
    '    return torch.argmax(logits, dim=1).cpu().numpy()',
    '',
    '',
    '# запись результата в блоки документа',
    'probabilities = self.model.predict(char_ids, char_mask, scalars,',
    '                                   return_proba=True)',
    'predictions = probabilities.argmax(axis=1)',
    '',
    'for block, pred_idx, probs in zip(valid_blocks, predictions,',
    '                                  probabilities):',
    '    block.classification_result = BlockClassificationResult(',
    '        type=BlockClassifiedType.from_index(int(pred_idx)),',
    '        confidence=float(probs[int(pred_idx)]),',
    '        is_start=0',
    '    )',
]

LISTING_ENCODER = [
    'class CharCNNEncoder(nn.Module):',
    '    def __init__(self, max_chars=160, char_emb_dim=32, out_dim=128,',
    '                 kernel_sizes=(3, 5, 7), dropout=0.2):',
    '        super().__init__()',
    '        # байтовый словарь: 0 = заполнитель, 1..255 = байты',
    '        self.char_emb = nn.Embedding(256, char_emb_dim, padding_idx=0)',
    '',
    '        per_kernel = out_dim // len(kernel_sizes)',
    '        self.convs = nn.ModuleList([',
    '            nn.Conv1d(char_emb_dim, per_kernel, kernel_size=k,',
    '                      padding=k // 2)',
    '            for k in kernel_sizes',
    '        ])',
    '        self._pad_dim = out_dim - per_kernel * len(kernel_sizes)',
    '        self.dropout = nn.Dropout(dropout)',
    '',
    '    @staticmethod',
    '    def encode_text(text, max_chars=160):',
    '        text = str(text) if text else ""',
    '        raw = [b for b in text.encode("utf-8", errors="ignore")',
    '               if b != 0][:max_chars]',
    '        ids = raw + [0] * (max_chars - len(raw))',
    '        mask = [1] * len(raw) + [0] * (max_chars - len(raw))',
    '        return ids, mask',
    '',
    '    def forward(self, char_ids, char_mask=None):',
    '        x = self.char_emb(char_ids)              # [N, C, E]',
    '        x = x.transpose(1, 2)                    # [N, E, C]',
    '',
    '        outs = []',
    '        for conv in self.convs:',
    '            h = torch.relu(conv(x))              # [N, K, C]',
    '            if char_mask is not None:',
    '                m = char_mask.unsqueeze(1)       # [N, 1, C]',
    '                h = h.masked_fill(~m, -1e9)      # заполнитель -> -inf',
    '            h = h.max(dim=2).values              # [N, K]',
    '            outs.append(h)',
    '',
    '        vec = torch.cat(outs, dim=-1)',
    '        if self._pad_dim > 0:',
    '            pad = torch.zeros(vec.size(0), self._pad_dim,',
    '                              device=vec.device)',
    '            vec = torch.cat([vec, pad], dim=-1)',
    '        return self.dropout(vec)',
]

LISTING_SAVE = [
    'def save(self, path: str):',
    '    os.makedirs(os.path.dirname(path), exist_ok=True)',
    '    torch.save(self.state_dict(), path)   # веса, включая кодировщик',
    '',
    '    config_path = path.replace(".pth", "_config.json")',
    '    config = {',
    '        "num_classes": self.num_classes,',
    '        "scalars_dim": self.scalars_dim,',
    '        "hidden_dim": self.hidden_dim,',
    '        "dropout_p": self.dropout_p,',
    '    }',
    '    with open(config_path, "w", encoding="utf-8") as f:',
    '        json.dump(config, f, indent=4)',
    '',
    '',
    '@classmethod',
    'def load(cls, path, device=None):',
    '    config_path = path.replace(".pth", "_config.json")',
    '    if not os.path.exists(config_path):',
    '        raise FileNotFoundError(f"Не найден конфиг: {config_path}")',
    '',
    '    with open(config_path, "r", encoding="utf-8") as f:',
    '        config = json.load(f)',
    '',
    '    model = cls(num_classes=config["num_classes"],',
    '                scalars_dim=config["scalars_dim"],',
    '                hidden_dim=config["hidden_dim"],',
    '                dropout=config["dropout_p"])',
    '    if device is not None:',
    '        model.device = device',
    '        model.to(device)',
    '',
    '    state_dict = torch.load(path, map_location=model.device)',
    '    model.load_state_dict(state_dict)',
    '    model.eval()',
    '    return model',
]


def build_appendix_g(doc):
    heading(doc, 'ПРИЛОЖЕНИЕ Г', 1)
    paragraph(doc, 'В приложении Г приведены алгоритмы нейросетевой модели: '
                   'прямой проход, обучение, подготовка признаков и '
                   'классификация документа. Каждый алгоритм сопровождается '
                   'фрагментом реализации.')

    heading(doc, 'Г.1 Алгоритм прямого прохода модели', 2)
    paragraph(doc, 'Модель обрабатывает документ как последовательность '
                   'блоков. Текстовое содержание каждого блока кодируется '
                   'свёрточной сетью по байтам, после чего совместное '
                   'представление с признаками оформления подаётся в '
                   'двунаправленную рекуррентную сеть. Последовательный блок '
                   'учитывает контекст как предыдущих, так и последующих '
                   'блоков, что позволяет различать одинаково оформленные '
                   'фрагменты, занимающие разные позиции в документе.')
    listing(doc, ALGO_FORWARD)
    caption(doc, 'Листинг Г.1 – Прямой проход модели', above=True)
    listing(doc, LISTING_FORWARD)

    heading(doc, 'Г.2 Алгоритм обучения модели', 2)
    paragraph(doc, 'Обучение выполняется по принципу «один документ — одна '
                   'последовательность»: батчем служит весь документ, а не '
                   'отдельный блок. Это позволяет рекуррентной сети работать с '
                   'полным контекстом документа. Функция потерь — '
                   'кросс-энтропийная с весами классов, компенсирующими '
                   'дисбаланс выборки: вес класса обратно пропорционален числу '
                   'его примеров в обучающем корпусе.')
    listing(doc, ALGO_TRAIN)
    caption(doc, 'Листинг Г.2 – Цикл обучения модели', above=True)
    listing(doc, LISTING_TRAIN)

    heading(doc, 'Г.3 Алгоритм подготовки признаков и нормализации', 2)
    paragraph(doc, 'Скалярные признаки нормализуются по глобальной статистике '
                   'обучающего корпуса: вычисляются среднее и стандартное '
                   'отклонение по всем блокам, а не по отдельному документу. '
                   'Статистика сохраняется вместе с моделью и применяется при '
                   'инференсе. Нормировка по документу на тестовой выборке '
                   'исказила бы распределение признаков относительно весов '
                   'сети, поэтому на инференсе используется именно сохранённая '
                   'статистика.')
    listing(doc, ALGO_TENSORS)
    caption(doc, 'Листинг Г.3 – Подготовка тензоров и нормализация', above=True)
    listing(doc, LISTING_TENSORS)

    heading(doc, 'Г.4 Алгоритм классификации документа', 2)
    paragraph(doc, 'В задачу классификации передаются только текстовые блоки с '
                   'вычисленными признаками: таблицы и рисунки исключены, '
                   'поскольку их тип установлен детерминированно. Для каждого '
                   'блока помимо типа сохраняется достоверность — '
                   'вероятность выбранного класса, что позволяет последующим '
                   'слоям конвейера отсеивать сомнительные решения.')
    listing(doc, ALGO_CLASSIFY)
    caption(doc, 'Листинг Г.4 – Предсказание и запись результата', above=True)
    listing(doc, LISTING_CLASSIFY)
    page_break(doc)


def build_appendix_d(doc):
    heading(doc, 'ПРИЛОЖЕНИЕ Д', 1)
    paragraph(doc, 'В приложении Д приведена реализация кодировщика текстового '
                   'содержания блока и порядок сохранения модели.')

    heading(doc, 'Д.1 Побайтовое кодирование текста', 2)
    paragraph(doc, 'Текст блока кодируется в байты кодировки UTF-8. '
                   'Побайтовое кодирование выбрано вместо словарного по двум '
                   'причинам: оно не требует внешнего словаря и работает для '
                   'любой лексики, включая аббревиатуры и опечатки; русский '
                   'текст в UTF-8 занимает два байта на символ, поэтому '
                   'словарь из 256 значений покрывает все байты без коллизий '
                   'между алфавитами. Значение 0 зарезервировано под '
                   'заполнитель последовательности переменной длины.')
    listing(doc, ALGO_ENCODER)
    caption(doc, 'Листинг Д.1 – Кодировщик текста (CharCNN)', above=True)
    listing(doc, LISTING_ENCODER)

    heading(doc, 'Д.2 Сохранение и загрузка модели', 2)
    paragraph(doc, 'Модель сохраняется целиком, включая веса кодировщика '
                   'текста: state_dict содержит все слои, поэтому при '
                   'загрузке восстанавливается и ветвь кодирования. '
                   'Гиперпараметры выносятся в отдельный файл конфигурации — '
                   'без него загрузить веса невозможно, поскольку размерности '
                   'входов задаются при создании модели.')
    caption(doc, 'Листинг Д.2 – Сохранение и загрузка модели', above=True)
    listing(doc, LISTING_SAVE)


def main():
    # путь к документу можно передать аргументом — удобно, если правки
    # восстановлены из истории версий и лежат в другом файле
    import sys as _sys
    target = Path(_sys.argv[1]) if len(_sys.argv) > 1 else OUT

    doc = Document(str(target))

    existing = [p.text.strip() for p in doc.paragraphs
                if p.style.name == 'Heading 1']
    if any(text.startswith('ПРИЛОЖЕНИЕ В') for text in existing):
        print('Приложение В уже существует — повторное добавление отменено, '
              'чтобы не задвоить разделы.')
        return

    build_appendix_v(doc)
    build_appendix_g(doc)
    build_appendix_d(doc)

    doc.save(str(target))
    print(f'приложения В, Г и Д добавлены: {target.resolve()}')
    print(f'параграфов: {len(doc.paragraphs)}, таблиц: {len(doc.tables)}')


if __name__ == '__main__':
    main()

