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

raw_dir = Path("gaz_bill") / "raw"
processed_dir = Path("gaz_bill") / "processed"
error_dir = Path("gaz_bill") / "error"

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
    with sqlite3.connect(db_path) as conn:
        return pd.read_sql_query("SELECT id, name, email, phone FROM clients", conn)

def extract_products_csv(csv_path: Path) -> pd.DataFrame:
    return pd.read_csv(csv_path, sep=";")

def extract_invoice_data(file_path: Path, ai_client) -> dict:
    try:
        if file_path.suffix.lower() == '.pdf':
            pages = convert_from_path(file_path, first_page=1, last_page=1)
            buffer = io.BytesIO()
            pages[0].save(buffer, format="JPEG")
            image_data = base64.b64encode(buffer.getvalue()).decode('utf-8')
        else:
            with open(file_path, "rb") as f:
                image_data = base64.b64encode(f.read()).decode('utf-8')

        invoice_info = ai_client.chat.completions.create(
            model="gpt-4o",
            response_model=InvoiceInfo,
            messages=[
                {
                    "role": "user",
                    "content": [
                        {"type": "text", "text": "Extract information from the image."},
                        {"type": "image_url", "image_url": {"url": f"data:image/jpeg;base64,{image_data}"}},
                    ],
                }
            ],
        )
        return invoice_info.model_dump()
    except Exception as e:
        print(f"Error processing file {file_path.name}: {e}")
        return None

def process_chunk(orders_chunk: list, clients_df: pd.DataFrame, products_df: pd.DataFrame):
    if not orders_chunk:
        return
    
    orders_df = pd.DataFrame(orders_chunk)
    df_merged = pd.merge(orders_df, clients_df, left_on="customer_id", right_on="id", how="left")
    df_merged = pd.merge(df_merged, products_df, left_on="product_id", right_on="id", how="left", suffixes=('_invoice', '_catalog'))

    df_merged['total_price'] = df_merged['quantity'] * df_merged['price_invoice']
    df_merged['prices_match'] = df_merged['price_invoice'] == df_merged['price_catalog']

    target_file = Path("final_report.csv")
    is_new_file = not target_file.exists()
    column_order = ['customer_name', 'email', 'description', 'quantity', 'price_invoice', 'price_catalog', 'total_price', 'prices_match']
    
    df_merged[column_order].to_csv(target_file, mode='a', header=is_new_file, index=False, sep=";")
    print(f"✅ Processed chunk: added {len(df_merged)} rows.")

if __name__ == "__main__":
    openai_client = instructor.from_openai(OpenAI())
    clients_df = extract_client_db(Path("clients.db"))
    products_df = extract_products_csv(Path("products.csv"))

    CHUNK_SIZE = 50
    current_chunk = []
    allowed_extensions = ('.png', '.jpg', '.jpeg', '.pdf')

    for file_path in raw_dir.iterdir():
        if file_path.is_file() and file_path.suffix.lower() in allowed_extensions:
            invoice_data = extract_invoice_data(file_path, openai_client)

            if invoice_data:
                for item in invoice_data["items"]:
                    order = {
                        "company_name": invoice_data["company_name"],
                        "customer_id": invoice_data["customer_id"],
                        "customer_name": invoice_data["customer_name"],
                        "invoice_number": invoice_data["invoice_number"],
                        "date": invoice_data["date"],
                        "description": item["description"],
                        "product_id": item["product_id"],
                        "quantity": item["quantity"],
                        "price": item["price"]
                    }
                    current_chunk.append(order)
                
                shutil.move(str(file_path), str(processed_dir / file_path.name))
            else:
                shutil.move(str(file_path), str(error_dir / file_path.name))

            if len(current_chunk) >= CHUNK_SIZE:
                process_chunk(current_chunk, clients_df, products_df)
                current_chunk = []

    if current_chunk:
        process_chunk(current_chunk, clients_df, products_df)