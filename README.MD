# Intelligent OCR-to-SQL Pipeline

A multimodal ETL pipeline for template-free data extraction from unstructured documents (PDF/IMG invoices) and their seamless integration into relational databases.

## Architecture & Design Decisions
* **Zero-shot Extraction:** The system bypasses fragile, classic Regular Expressions (RegEx). Instead, it leverages a multimodal vision model coupled with the `instructor` library, strictly enforcing deterministic JSON schema generation.
* **Strict Data Validation:** Prior to ingestion, payloads are cast to `Pydantic` models. Records with type coercion failures (e.g., receiving a string instead of a valid datetime object) are immediately rejected, guaranteeing absolute database integrity.
* **Transformation Logic:** The script reconciles the extracted payloads with an existing client database (`SQLite`) and a master product catalog (`CSV`) using vectorized `Pandas` joins (`pd.merge`).
* **State Management:** File-system-based artifact orchestration (`raw/`, `processed/`, `error/` directories). This guarantees the isolation of failed transactions and streamlines pipeline observability and debugging.

## Prerequisites
* Python 3.10+
* Dependencies: `pandas`, `pydantic`, `instructor`, `openai`, `pdf2image`

## Quickstart
```bash
git clone [https://github.com/C8nraAD/OCR-with-SQL](https://github.com/C8nraAD/OCR-with-SQL)
pip install -r requirements.txt
python etl.py