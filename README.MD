# Intelligent OCR-to-SQL Pipeline

Multimodalny potok ETL do bezszablonowej ekstrakcji danych z nieustrukturyzowanych dokumentów (faktury PDF/IMG) i ich integracji z relacyjnymi bazami danych. 



## Architektura i Decyzje Projektowe
* **Ekstrakcja (Zero-shot):** System nie używa klasycznych wyrażeń regularnych (RegEx). Zamiast tego wykorzystuje model wizyjny w architekturze połączonej z biblioteką `Instructor`, wymuszając zwracanie danych w ścisłym formacie JSON.
* **Walidacja Danych:** Przed zapisem dane są rzutowane na obiekty `Pydantic`. Odrzucane są rekordy z błędnym typowaniem (np. string w miejscu daty), co gwarantuje integralność bazy.
* **Logika Transformacji:** Skrypt łączy wyciągnięte dane z istniejącą bazą klientów (`SQLite`) i katalogiem produktów (`CSV`) za pomocą złączeń w `Pandas` (`pd.merge`). 
* **Zarządzanie Stanem:** Architektura oparta na systemie plików (foldery `raw/`, `processed/`, `error/`). Gwarantuje to izolację błędnych transakcji i ułatwia debugowanie.

## Wymagania
* Python 3.10+
* `requirements.txt`: pandas, pydantic, instructor, openai, pdf2image

## Uruchomienie środowiska
```bash
git clone [https://github.com/C8nraAD/OCR-with-SQL]

pip install -r requirements.txt
python etl.py