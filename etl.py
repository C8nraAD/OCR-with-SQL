import os
import sqlite3
import io
import base64
from datetime import date
from pathlib import Path
import shutil

from dotenv import load_dotenv
import pandas as pd
from openai import OpenAI
import instructor
from pydantic import BaseModel
from pdf2image import convert_from_path


load_dotenv()
folder_raw = Path("gaz_bill") / "raw"
folder_processed = Path("gaz_bill") / "processed"
folder_error = Path("gaz_bill") / "error"

class InvoiceInfoItem(BaseModel):
    description: str
    product_id: int
    quantity: int
    price: float

class InvoiceInfo(BaseModel):
    company_name: str
    customer_id: int
    customer_name: str
    invoice_number: int
    date: date
    items: list[InvoiceInfoItem]



def extract_client_db(db_path: Path) -> pd.DataFrame:
    """Pobiera dane klientów z bazy SQLite."""
    with sqlite3.connect(db_path) as conn:
        query = "SELECT id, name, email, phone FROM clients"
        return pd.read_sql_query(query, conn)

def extract_products_csv(sciezka_csv: Path) -> pd.DataFrame:
    """Pobiera cennik z pliku CSV."""
    return pd.read_csv(sciezka_csv, sep=";")

def wyciagnij_dane_z_faktury(sciezka_pliku: Path, klient_ai) -> dict:
    """Wyciąga dane z obrazka lub PDF używając GPT-4o."""
    try:
        if sciezka_pliku.suffix.lower() == '.pdf':
            strony = convert_from_path(sciezka_pliku, first_page=1, last_page=1)
            bufor = io.BytesIO()
            strony[0].save(bufor, format="JPEG")
            image_data = base64.b64encode(bufor.getvalue()).decode('utf-8')
        else:
            with open(sciezka_pliku, "rb") as f:
                image_data = base64.b64encode(f.read()).decode('utf-8')

        invoice_info = klient_ai.chat.completions.create(
            model="gpt-4o",
            response_model=InvoiceInfo,
            messages=[
                {
                    "role": "user",
                    "content": [
                        {"type": "text", "text": "Wypakuj informacje z obrazka."},
                        {"type": "image_url", "image_url": {"url": f"data:image/jpeg;base64,{image_data}"}},
                    ],
                }
            ],
        )
        return invoice_info.model_dump()

    except Exception as e:
        print(f" Błąd przy pliku {sciezka_pliku.name}: {e}")
        return None

if __name__ == "__main__":
    klient_openai = instructor.from_openai(OpenAI())

    
    clients_df = extract_client_db(Path("clients.db"))
    products_df = extract_products_csv(Path("products.csv"))

    wszystkie_zamowienia = []
    dopuszczalne_rozszerzenia = ('.png', '.jpg', '.jpeg', '.pdf')

    for sciezka_pliku in folder_raw.iterdir():
        if sciezka_pliku.is_file() and sciezka_pliku.suffix.lower() in dopuszczalne_rozszerzenia:
            print(f"Skanowanie: {sciezka_pliku.name}...")
            dane_faktury = wyciagnij_dane_z_faktury(sciezka_pliku, klient_openai)

            if dane_faktury:
                # Spłaszczanie JSON-a do listy słowników (jak w Twoim starym kodzie)
                for item in dane_faktury["items"]:
                    order = {
                        "company_name": dane_faktury["company_name"],
                        "customer_id": dane_faktury["customer_id"],
                        "customer_name": dane_faktury["customer_name"],
                        "invoice_number": dane_faktury["invoice_number"],
                        "date": dane_faktury["date"],
                        "description": item["description"],
                        "product_id": item["product_id"],
                        "quantity": item["quantity"],
                        "price": item["price"] # Cena z obrazka
                    }
                    wszystkie_zamowienia.append(order)
                
          
                shutil.move(str(sciezka_pliku), str(folder_processed / sciezka_pliku.name))
            else:
                 
                shutil.move(str(sciezka_pliku), str(folder_error / sciezka_pliku.name))

    # 3. TRANSFORM & LOAD
    if wszystkie_zamowienia:
        zamowienia_df = pd.DataFrame(wszystkie_zamowienia)
        
        # Łączenie
        df_merged = pd.merge(zamowienia_df, clients_df, left_on="customer_id", right_on="id", how="left")
        df_merged = pd.merge(df_merged, products_df, left_on="product_id", right_on="id", how="left", suffixes=('_faktura', '_katalog'))

       
        df_merged['total_price'] = df_merged['quantity'] * df_merged['price_faktura']
        df_merged['ceny_sie_zgadzaja'] = df_merged['price_faktura'] == df_merged['price_katalog']

        # Zapis do pliku końcowego 
        plik_docelowy = Path("raport_koncowy.csv")
        plik_nie_istnieje = not plik_docelowy.exists()
        
        # Formatowanie docelowe
        nowa_kolejnosc = ['customer_name', 'email', 'description', 'quantity', 'price_faktura', 'price_katalog', 'total_price', 'ceny_sie_zgadzaja']
        
        df_merged[nowa_kolejnosc].to_csv(plik_docelowy, mode='a', header=plik_nie_istnieje, index=False, sep=";")
        print(f"✅ Dodano {len(df_merged)} nowych wierszy do raportu.")
    else:
        print("📭 Brak nowych, poprawnych faktur w folderze raw.")
    