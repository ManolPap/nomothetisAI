# Πεδίο 23 — Assumptions, Limitations & Production Roadmap

> Τι υποθέτει το prototype, τι αλλάζει στο production, και πού χρειάζεται δουλειά.

**Σχετικά:** [PRESENTATION.md](./PRESENTATION.md) · [OpenGov Public API](https://opengov.gr/public-api-documentation/)

---

## 1. Στόχος & ροή

**Στόχος:** Σύνδεση **σχολίων διαβούλευσης** με **νομοτεχνικές αλλαγές** (diffs) — όχι απλώς με αριθμούς άρθρων.

```mermaid
flowchart LR
    A[1. Upload PDF<br/>αρχικός + τελικός] --> B[2. Split σε άρθρα]
    B --> C[3. Compare & Align<br/>εντοπισμός αλλαγών]
    C --> D[4. Diff Viewer<br/>μία γραμμή = μία αλλαγή]
    D --> E[5. Attribution<br/>σχόλιο ↔ αλλαγή]
    E --> F[6. Έκθεση<br/>υιοθετημένα σχόλια]
```




| Βήμα               | Τι παράγεται                                        |
| ------------------ | --------------------------------------------------- |
| Split              | `ArticleOut[]` ανά PDF (`article_number` από regex) |
| Compare & Align    | `ArticleDiffOut[]` — κάθε row = **μία αλλαγή**      |
| Pre-filter σχολίων | Υποσύνολο σχολίων ανά diff row (βοηθητικό)          |
| LLM Attribution    | `contribution_likelihood` — **σχόλιο ↔ αλλαγή**     |
| Έκθεση             | Preview + summaries από `adopted: true`             |




### Δύο επίπεδα matching


| Επίπεδο                 | Τεχνολογία                             | Σκοπός                                           |
| ----------------------- | -------------------------------------- | ------------------------------------------------ |
| Άρθρο αρχικού ↔ τελικού | Semantic (embeddings 70% + TF-IDF 30%) | Εντοπισμός **ποια αλλαγή** έγινε                 |
| Σχόλιο ↔ αλλαγή         | LLM (Gemini)                           | Κρίνει αν το σχόλιο συνέβαλε **σε αυτή τη diff** |


Το pre-filter (`target_article_number` ∈ αριθμοί του diff row) **στενεύει** τα σχόλια πριν το LLM. Η τελική σύνδεση γίνεται στο LLM με αρχικό + τελικό κείμενο.

---



## 2. Prototype vs Production (σύνοψη)


| Περιοχή     | Prototype                             | Production                                            |
| ----------- | ------------------------------------- | ----------------------------------------------------- |
| **Σχόλια**  | XLS export → ETL script → static JSON | OpenGov API → **preprocessing layer** → runtime store |
| PDF         | Χειροκίνητο upload                    | Χειροκίνητο upload                                    |
| Διαβούλευση | Implicit 1:1 (post 5053)              | Implicit 1:1 ανά workflow                             |
| Attribution | LLM σχόλιο ↔ αλλαγή                   | Ίδιο + πιθανό χαλάρωμα pre-filter                     |
| State       | `localStorage`                        | Server-side persistence                               |
| Έκθεση      | Preview UI                            | + export DOCX/PDF, versioning                         |


---



## 3. Σχόλια — η κεντρική διαφορά prototype / production



### 3.1 Prototype data path (όπως είναι σήμερα)

```mermaid
flowchart LR
    A[Διαβούλευση opengov.gr] --> B[XLS export<br/>comments_5053.xls]
    B --> C[convert_comments_xls_to_json.py<br/>δική μας ETL]
    C --> D[legislative_comments.json]
    D --> E[loader.py<br/>lru_cache]
    E --> F[Attribution + Έκθεση]
```



**Σημαντικό:** Το XLS προέρχεται από την πραγματική διαβούλευση, αλλά το `legislative_comments.json` **δεν είναι raw OpenGov data** — είναι προϊόν της δικής μας ETL. Το runtime (attribution, έκθεση) διαβάζει **μόνο το JSON**, όχι το API.

### 3.2 Τι κάνει η ETL (`convert_comments_xls_to_json.py`)

Μετατροπή **1:1** (μία γραμμή XLS → μία εγγραφή JSON). Δεν αντιγράφει σχόλια σε πολλά άρθρα — αν το ίδιο κείμενο εμφανίζεται σε 10 άρθρα, το XLS έχει ήδη **10 ξεχωριστές γραμμές** με διαφορετικό `κωδικός σχολίου`.


| XLS column        | → JSON field            | Μετασχηματισμός                                                            |
| ----------------- | ----------------------- | -------------------------------------------------------------------------- |
| `κωδικός σχολίου` | `id`                    | `_stringify()` (float → int string)                                        |
| `άρθρο`           | `target_article_number` | `_extract_article_number()` από title (regex «Άρθρο N»)                    |
| `σχολιαστής`      | `participant`           | as-is                                                                      |
| `σχόλιο`          | `text`                  | as-is                                                                      |
| —                 | `title`                 | Γράφεται στο JSON αλλά **δεν** είναι στο `StoredLegislativeComment` schema |


**Runtime schema** (`StoredLegislativeComment`):

```python
id, target_article_number, text, participant
```



### 3.3 Production data path (στόχος)

```mermaid
flowchart LR
    A[OpenGov API] --> B[Preprocessing layer<br/>νέο — αντικαθιστά ETL]
    B --> C[Normalized comments store<br/>DB / cache]
    C --> D[loader interface]
    D --> E[Attribution + Έκθεση]
```



Το API **δεν** επιστρέφει έτοιμο `StoredLegislativeComment`. Χρειάζεται preprocessing που αναπαράγει (ή βελτιώνει) ό,τι κάνει σήμερα η ETL:


| Βήμα preprocessing                          | Γιατί                                                                                 |
| ------------------------------------------- | ------------------------------------------------------------------------------------- |
| Paginated fetch (`GET /post/{id}/comments`) | Λίστα σχολίων διαβούλευσης                                                            |
| Enrich ανά σχόλιο (`GET /comment/{id}`)     | `meta` (π.χ. `article_unique_id`)                                                     |
| **Mapping →** `target_article_number`       | Το list endpoint δεν δίνει αριθμό άρθρου — σήμερα το παίρνουμε από XLS column `άρθρο` |
| `strip_tags()` στο `content`                | API HTML vs καθαρό κείμενο στο JSON                                                   |
| `author` → `participant`                    | Διαφορετικό field name                                                                |
| Normalize `id`                              | Σταθερό string format                                                                 |
| Cache με TTL + `consultation_id` scope      | Αντικαθιστά static file + `lru_cache`                                                 |


> **Αυτό είναι το κεντρικό P0 gap:** όχι απλά «αντικατάσταση αρχείου με API call», αλλά **νέο preprocessing layer** που παράγει το ίδιο normalized schema που περιμένει ο κώδικας attribution/έκθεσης.



### 3.4 Πού συνδέεται το JSON σήμερα (coupling)

Το `legislative_comments.json` δεν χρησιμοποιείται μόνο στο pre-filter. Coupling σε **3 σημεία**:


| Αρχείο                   | Χρήση JSON                                                                  |
| ------------------------ | --------------------------------------------------------------------------- |
| `loader.py`              | Φόρτωση όλων των σχολίων (`lru_cache`, process-lifetime)                    |
| `llm_attribution.py`     | Pre-filter + LLM input                                                      |
| `consultation_report.py` | `_canonical_comment_mapping()` — validation `comment_id` ↔ `article_number` |
| `consultation_report.py` | `_canonical_participant_mapping()` — `participants_total`                   |


Στο production, **όλα** αυτά πρέπει να δείχνουν στο normalized store (όχι σε static file).

### 3.5 Pre-filter (runtime — όχι ETL)

```python
# llm_attribution.py
nums = {initial.article_number, final.article_number}  # strip()
comments where comment.target_article_number in nums
```

- **1 diff row = 1 attribution call** (frontend στέλνει 1 `item` ανά κλικ).
- API υποστηρίζει έως 30 items/request — δεν χρησιμοποιείται batch σήμερα.
- Ίδιο κείμενο σε πολλά άρθρα = **ξεχωριστές εγγραφές** στο JSON (διαφορετικά `id`), μία ανά diff row.
- Στο production, μελλοντικό **χαλάρωμα** pre-filter (γειτονικά άρθρα) — το LLM εξακολουθεί να κρίνει σχόλιο ↔ αλλαγή.

---



## 4. Άλλα prototype couplings (εύκολα ξεχνιούνται)



### 4.1 PDF split — ξεχωριστό pipeline


|                  | Σχόλια                                                           | PDF                               |
| ---------------- | ---------------------------------------------------------------- | --------------------------------- |
| Πηγή             | XLS → ETL → JSON                                                 | Upload → PDFPlumber → regex split |
| `article_number` | Από `_extract_article_number()` στο ETL                          | Από regex στο PDF text            |
| Σύνδεση          | Pre-filter: `target_article_number` == `article_number` του diff | —                                 |


Στην πράξη ταιριάζουν (ίδια αρίθμηση διαβούλευσης). Στο production, **και τα δύο pipelines** πρέπει να παραμένουν aligned — το preprocessing σχολίων και το PDF split είναι ανεξάρτητα.

### 4.2 Έκθεση — `article_number` από τελικό PDF

```typescript
// reportPayload.ts
article_number = diff.new_article?.article_number ?? diff.old_article?.article_number
```

Η έκθεση ομαδοποιεί ανά **τελικό** άρθρο (αν υπάρχει). Validation ελέγχει ότι `comment_id` ανήκει στο canonical `target_article_number` από τη βάση σχολίων — όχι απαραίτητα στον τελικό αριθμό.

### 4.3 Frontend — dead field

Το frontend στέλνει `legislative_comments: []` στο attribution request — **αγνοείται** από το backend. Τα σχόλια φορτώνονται πάντα server-side.

### 4.4 Διαβούλευση — χωρίς explicit binding

- Δεν υπάρχει `post_id` / `site_id` στο state.
- Ένα global JSON file ανά deployment (σήμερα post 5053).
- Στο production: implicit 1:1 ανά workflow — χρειάζεται consultation context στο session/store.



### 4.5 State & persistence

- `localStorage` — articles, diffs, attribution results, report draft.
- PDF files **δεν** persist-άρονται (μόνο parsed output).
- Restart backend → ίδιο JSON (μέχρι αλλαγή αρχείου + restart για `lru_cache`).



### 4.6 Gemini dependency

- **Compare:** embeddings (`FEATURE_FIELD_23_GOOGLE_API_KEY`)
- **Attribution + έκθεση:** LLM calls
- Χωρίς key → compare/attribution/έκθεση αποτυγχάνουν ή fallback

---



## 5. Πραγματικά gaps ανά τομέα



### 5.1 Σχόλια (P0)


| #   | Gap                                                                           |
| --- | ----------------------------------------------------------------------------- |
| G1  | Static JSON + manual ETL αντί live API + preprocessing layer                  |
| G2  | `loader.py` — single file, `lru_cache`, χωρίς consultation scope              |
| G3  | Preprocessing mapping `target_article_number` (σήμερα από XLS `άρθρο` column) |
| G4  | HTML content, pagination, `author` → `participant`                            |
| G5  | `consultation_report.py` validation/participants coupling στο static JSON     |




### 5.2 PDF (P2/P3)


| #   | Gap                             |
| --- | ------------------------------- |
| G1  | Scanned PDFs / χωρίς text layer |
| G2  | Timeout σε μεγάλα αρχεία        |
| G3  | Temp file ανά request           |




### 5.3 Compare & Align (P1/P2)


| #   | Gap                                 |
| --- | ----------------------------------- |
| G1  | Σταθερά thresholds (0.6, 70/30)     |
| G2  | Sync endpoint — blocking            |
| G3  | Αποτελέσματα μόνο σε `localStorage` |




### 5.4 Attribution (P1/P2)


| #   | Gap                                             |
| --- | ----------------------------------------------- |
| G1  | LLM inconsistency — human adoption ως safeguard |
| G2  | Χωρίς audit trail                               |
| G3  | Manual attribution ανά diff row (όχι batch)     |




### 5.5 Έκθεση (P1/P2)


| #   | Gap                       |
| --- | ------------------------- |
| G1  | Validation vs static JSON |
| G2  | Χωρίς export DOCX/PDF     |
| G3  | Χωρίς versioning          |




### 5.6 Infrastructure (P1/P2)


| #   | Gap                                              |
| --- | ------------------------------------------------ |
| G1  | `localStorage` — χωρίς multi-device              |
| G2  | Χωρίς health check / circuit breaker για OpenGov |
| G3  | Secrets σε `.env`                                |


---



## 6. Production plan



### P0 — Σχόλια

1. `CommentsPreprocessor` (αντικαθιστά `convert_comments_xls_to_json.py` στο runtime path):
  - Fetch paginated από OpenGov API
  - Enrich + map → `StoredLegislativeComment`
  - Output: DB/cache keyed by `post_id` + `site_id`
2. `CommentStore` **interface** αντί `loader.py` + `lru_cache`:
  - `get_comments(consultation_id) -> tuple[StoredLegislativeComment, ...]`
  - Dev fallback: `FileCommentStore` (τρέχον JSON)
3. **Ενημέρωση coupling points:** `llm_attribution.py`, `consultation_report.py` → `CommentStore`



### P1 — Workflow & έκθεση

- Server-side session persistence
- Dynamic validation στην έκθεση (από CommentStore)
- Consultation context στο state (`post_id`, `site_id`)



### P2 — UX & παραδοτέα

- Χαλάρωμα pre-filter (γειτονικά άρθρα)
- Export DOCX
- Background compare για μεγάλους νόμους
- Report versioning



### P3 — Quality & compliance

- LLM audit trail
- OCR fallback
- Configurable compare thresholds

---



## 7. Αρχεία αναφοράς


| Τομέας                   | Αρχείο                                                                    |
| ------------------------ | ------------------------------------------------------------------------- |
| **ETL (prototype only)** | `backend/app/features/field_23/data/convert_comments_xls_to_json.py`      |
| **Static data**          | `backend/app/features/field_23/data/legislative_comments.json`            |
| **Loader**               | `backend/app/features/field_23/services/comments/loader.py`               |
| **Pre-filter + LLM**     | `backend/app/features/field_23/services/comments/llm_attribution.py`      |
| **Report validation**    | `backend/app/features/field_23/services/comments/consultation_report.py`  |
| **Schema**               | `backend/app/features/field_23/schemas.py`                                |
| **Compare**              | `backend/app/features/field_23/services/comparison/pipeline.py`           |
| **PDF split**            | `backend/app/features/field_23/services/documents/split_text/splitter.py` |
| **Frontend flow**        | `frontend/src/features/field23/pages/Field23Page.tsx`                     |
| **Attribution UI**       | `frontend/src/features/field23/components/Step4DiffViewer.tsx`            |
| **Report payload**       | `frontend/src/features/field23/reportPayload.ts`                          |
| **Session**              | `frontend/src/features/field23/state/persist.ts`                          |


---



## 8. Συμπέρασμα

Το prototype αποδεικνύει τη ροή: **αλλαγές** → **σχόλιο ↔ αλλαγή (LLM)** → **έκθεση (human adoption)**.

Το κεντρικό production gap δεν είναι «βάλε API αντί για JSON». Είναι:

> **OpenGov API → preprocessing layer →** `StoredLegislativeComment` **store**

Η σημερινή ETL (`convert_comments_xls_to_json.py`) κάνει αυτή τη normalisation offline. Στο production, το ίδιο (ή καλύτερο) preprocessing πρέπει να τρέχει στο import path — και **3 σημεία του κώδικα** (loader, attribution, έκθεση) πρέπει να decouple-αρούν από το static file.

Τα PDF παραμένουν χειροκίνητα. Το pre-filter παραμένει βοηθητικό βήμα πριν το LLM, όχι τελικός μηχανισμός matching.