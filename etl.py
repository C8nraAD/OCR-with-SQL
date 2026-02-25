import asyncio
import base64
import io
import shutil
import sqlite3
from datetime import date
from pathlib import Path

import pandas as pd
from dotenv import load_dotenv
from openai import AsyncOpenAI
import instructor
from pydantic import BaseModel
from pdf2image import convert_from_path

load_dotenv()

RAW_DIR = Path("gaz_bill/raw")
PROCESSED_DIR = Path("gaz_bill/processed")
ERROR_DIR = Path("gaz_bill/error")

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

def get_client_db(db_path: Path) -> pd.DataFrame:
    with sqlite3.connect(db_path) as conn:
        return pd.read_sql_query("SELECT id, name, email, phone FROM clients", conn)

def encode_image_sync(file_path: Path) -> str:
    """CPU-bound task for extracting and encoding image data."""
    if file_path.suffix.lower() == '.pdf':
        pages = convert_from_path(file_path, first_page=1, last_page=1)
        buffer = io.BytesIO()
        pages[0].save(buffer, format="JPEG")
        return base64.b64encode(buffer.getvalue()).decode('utf-8')
    
    with open(file_path, "rb") as f:
        return base64.b64encode(f.read()).decode('utf-8')

async def extract_invoice_data(file_path: Path, ai_client) -> dict:
    try:
        loop = asyncio.get_running_loop()
        image_data = await loop.run_in_executor(None, encode_image_sync, file_path)

        invoice_info = await ai_client.chat.completions.create(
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
        return {"file_path": file_path, "data": invoice_info.model_dump()}
    except Exception as e:
        print(f"Error processing {file_path.name}: {e}")
        return {"file_path": file_path, "data": None}

def process_pandas_chunk(orders: list, clients_df: pd.DataFrame, products_df: pd.DataFrame):
    if not orders:
        return

    df = pd.DataFrame(orders)
    df = pd.merge(df, clients_df, left_on="customer_id", right_on="id", how="left")
    df = pd.merge(df, products_df, left_on="product_id", right_on="id", how="left", suffixes=('_invoice', '_catalog'))

    df['total_price'] = df['quantity'] * df['price_invoice']
    df['prices_match'] = df['price_invoice'] == df['price_catalog']

    target_file = Path("final_report.csv")
    cols = ['customer_name', 'email', 'description', 'quantity', 'price_invoice', 'price_catalog', 'total_price', 'prices_match']
    
    df[cols].to_csv(target_file, mode='a', header=not target_file.exists(), index=False, sep=";")

async def main():
    ai_client = instructor.from_openai(AsyncOpenAI())
    clients_df = get_client_db(Path("clients.db"))
    products_df = pd.read_csv("products.csv", sep=";")

    files = [f for f in RAW_DIR.iterdir() if f.is_file() and f.suffix.lower() in ('.png', '.jpg', '.jpeg', '.pdf')]
    CHUNK_SIZE = 10 

    for i in range(0, len(files), CHUNK_SIZE):
        chunk_files = files[i:i + CHUNK_SIZE]
        
        # Asynchronous API requests
        tasks = [extract_invoice_data(f, ai_client) for f in chunk_files]
        results = await asyncio.gather(*tasks)

        pandas_chunk = []
        for res in results:
            file_path, data = res["file_path"], res["data"]
            
            if data:
                for item in data.pop("items"):
                    pandas_chunk.append({**data, **item})
                shutil.move(str(file_path), str(PROCESSED_DIR / file_path.name))
            else:
                shutil.move(str(file_path), str(ERROR_DIR / file_path.name))

        process_pandas_chunk(pandas_chunk, clients_df, products_df)

if __name__ == "__main__":
    asyncio.run(main())