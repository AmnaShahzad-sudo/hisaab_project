from fastapi import FastAPI, UploadFile, File
from fastapi.responses import FileResponse
from sklearn.linear_model import LinearRegression
from ollama import chat
import pandas as pd
import io
import os
from fastapi.middleware.cors import CORSMiddleware


# Local LLM used by the Copilot fallback. Override with the HISAAB_LLM_MODEL
# environment variable, e.g. "qwen2.5:7b" or "llama3.1".
LLM_MODEL = os.getenv("HISAAB_LLM_MODEL", "llama3.1")


app = FastAPI(title="Hisaab API")


app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


current_file = None


@app.get("/")
def home():
    return {
        "message": "Hisaab backend is running!"
    }


# Find the latest uploaded/cleaned file
def get_current_file():

    global current_file

    # If current_file is already available
    if current_file is not None and os.path.exists(current_file):
        return current_file

    # Look for cleaned files first
    processed_folder = "data/processed"

    if os.path.exists(processed_folder):

        cleaned_files = [
            os.path.join(processed_folder, file)
            for file in os.listdir(processed_folder)
            if file.endswith(".csv")
        ]

        if cleaned_files:
            latest_file = max(
                cleaned_files,
                key=os.path.getmtime
            )

            current_file = latest_file

            return current_file

    # If no cleaned file exists, look for raw files
    raw_folder = "data/raw"

    if os.path.exists(raw_folder):

        raw_files = [
            os.path.join(raw_folder, file)
            for file in os.listdir(raw_folder)
            if file.endswith(".csv")
            or file.endswith(".xlsx")
        ]

        if raw_files:
            latest_file = max(
                raw_files,
                key=os.path.getmtime
            )

            current_file = latest_file

            return current_file

    return None


@app.post("/upload")
async def upload_file(file: UploadFile = File(...)):

    global current_file

    contents = await file.read()

    if file.filename.endswith(".csv"):
        df = pd.read_csv(
            io.BytesIO(contents)
        )

    elif file.filename.endswith(".xlsx"):
        df = pd.read_excel(
            io.BytesIO(contents)
        )

    else:
        return {
            "error": "Only CSV and Excel files are allowed."
        }

    save_path = os.path.join(
        "data",
        "raw",
        file.filename
    )

    current_file = save_path

    with open(save_path, "wb") as f:
        f.write(contents)

    return {
        "filename": file.filename,
        "rows": len(df),
        "columns": list(df.columns),
        "saved_to": save_path
    }


@app.get("/check-data")
def check_data():

    file_path = "data/raw/test_sales.csv"

    df = pd.read_csv(file_path)

    return {
        "rows": len(df),
        "columns": list(df.columns),
        "missing_values": df.isnull().sum().to_dict(),
        "duplicate_rows": int(
            df.duplicated().sum()
        ),
        "data_types": df.dtypes.astype(str).to_dict()
    }


@app.get("/clean-data")
def clean_data():

    global current_file

    current_file = get_current_file()

    if current_file is None:
        return {
            "error": "No file has been uploaded yet."
        }

    if current_file.endswith(".csv"):
        df = pd.read_csv(current_file)

    else:
        df = pd.read_excel(current_file)

    original_rows = len(df)

    # Count duplicate rows before cleaning
    duplicates_removed = int(
        df.duplicated().sum()
    )

    # Remove duplicate rows
    df = df.drop_duplicates()

    # Convert Date column into proper date format
    invalid_dates = 0

    if "Date" in df.columns:

        df["Date"] = pd.to_datetime(
            df["Date"],
            errors="coerce"
        )

        invalid_dates = int(
            df["Date"].isnull().sum()
        )

    # Fill missing numeric values with 0
    numeric_columns = df.select_dtypes(
        include=["number"]
    ).columns

    for column in numeric_columns:

        df[column] = df[column].fillna(0)

    # Fill missing text values with Unknown
    text_columns = df.select_dtypes(
        include=["object", "string"]
    ).columns

    for column in text_columns:

        df[column] = df[column].fillna(
            "Unknown"
        )

    # Create cleaned file name
    filename = os.path.basename(
        current_file
    )

    name, extension = os.path.splitext(
        filename
    )

    # Prevent cleaned_cleaned_filename
    if name.startswith("cleaned_"):

        name = name.replace(
            "cleaned_",
            "",
            1
        )

    output_file = os.path.join(
        "data",
        "processed",
        "cleaned_" + name + ".csv"
    )

    # Save cleaned dataset
    df.to_csv(
        output_file,
        index=False
    )

    # Make cleaned file the current dataset
    current_file = output_file

    return {
        "message": "Data cleaned successfully!",
        "original_rows": original_rows,
        "rows_after_cleaning": len(df),
        "duplicates_removed": duplicates_removed,
        "invalid_dates": invalid_dates,
        "missing_values_remaining": int(
            df.isnull().sum().sum()
        ),
        "saved_to": output_file
    }


@app.get("/download-cleaned-data")
def download_cleaned_data():

    current = get_current_file()

    if current is None:
        return {
            "error": "No cleaned file is available."
        }

    # Make sure it is actually a cleaned file
    if "processed" not in current:
        return {
            "error": "Please clean the data first."
        }

    if not os.path.exists(current):
        return {
            "error": "Cleaned file not found."
        }

    return FileResponse(
        path=current,
        filename="cleaned_data.csv",
        media_type="text/csv"
    )


@app.get("/summary")
def dataset_summary():

    current = get_current_file()

    if current is None:
        return {
            "error": "No file has been uploaded yet."
        }

    if current.endswith(".csv"):
        df = pd.read_csv(current)

    else:
        df = pd.read_excel(current)

    summary = {}

    for column in df.columns:

        summary[column] = {
            "data_type": str(
                df[column].dtype
            ),
            "missing_values": int(
                df[column].isnull().sum()
            ),
            "unique_values": int(
                df[column].nunique()
            )
        }

    return {
        "rows": len(df),
        "columns": list(df.columns),
        "summary": summary
    }


@app.get("/analytics")
def analytics():

    current = get_current_file()

    if current is None:
        return {
            "error": "No file has been uploaded yet."
        }

    if current.endswith(".csv"):
        df = pd.read_csv(current)

    else:
        df = pd.read_excel(current)

    total_quantity = 0
    total_sales = 0
    average_price = 0
    best_product = None

    if "Quantity" in df.columns:

        total_quantity = int(
            df["Quantity"].sum()
        )

    if (
        "Price" in df.columns
        and "Quantity" in df.columns
    ):

        total_sales = float(
            (
                df["Price"]
                * df["Quantity"]
            ).sum()
        )

    if "Price" in df.columns:

        average_price = float(
            df["Price"].mean()
        )

    if (
        "Product" in df.columns
        and "Quantity" in df.columns
    ):

        product_sales = (
            df.groupby("Product")[
                "Quantity"
            ].sum()
        )

        best_product = (
            product_sales.idxmax()
        )

    return {
        "total_quantity": total_quantity,
        "total_sales": total_sales,
        "average_price": average_price,
        "best_selling_product": best_product
    }


@app.get("/charts")
def chart_data():

    current = get_current_file()

    if current is None:
        return {
            "error": "No file has been uploaded yet."
        }

    if current.endswith(".csv"):
        df = pd.read_csv(current)

    else:
        df = pd.read_excel(current)

    result = {}

    # Sales by product
    if (
        "Product" in df.columns
        and "Quantity" in df.columns
        and "Price" in df.columns
    ):

        product_sales = (
            df.assign(
                Sales=(
                    df["Quantity"]
                    * df["Price"]
                )
            )
            .groupby("Product")[
                "Sales"
            ]
            .sum()
        )

        result["sales_by_product"] = (
            product_sales.to_dict()
        )

    # Quantity by product
    if (
        "Product" in df.columns
        and "Quantity" in df.columns
    ):

        quantity_by_product = (
            df.groupby("Product")[
                "Quantity"
            ]
            .sum()
        )

        result["quantity_by_product"] = (
            quantity_by_product.to_dict()
        )

    # Sales over time
    if (
        "Date" in df.columns
        and "Quantity" in df.columns
        and "Price" in df.columns
    ):

        df["Date"] = pd.to_datetime(
            df["Date"],
            errors="coerce"
        )

        df["Sales"] = (
            df["Quantity"]
            * df["Price"]
        )

        sales_over_time = (
            df.dropna(
                subset=["Date"]
            )
            .groupby("Date")[
                "Sales"
            ]
            .sum()
        )

        result["sales_over_time"] = {

            str(date.date()):
            float(sales)

            for date, sales
            in sales_over_time.items()
        }

    return result


@app.get("/preview")
def preview_data():

    current = get_current_file()

    if current is None:
        return {
            "error": "No file has been uploaded yet."
        }

    if current.endswith(".csv"):
        df = pd.read_csv(current)

    else:
        df = pd.read_excel(current)

    return {
        "columns": list(
            df.columns
        ),

        "rows": (
            df.head(5)
            .fillna("")
            .to_dict(
                orient="records"
            )
        )
    }


@app.get("/data-quality")
def data_quality():

    current = get_current_file()

    if current is None:
        return {
            "error": "No file has been uploaded yet."
        }

    if current.endswith(".csv"):
        df = pd.read_csv(current)

    else:
        df = pd.read_excel(current)

    return {
        "total_rows": len(df),

        "total_columns": len(
            df.columns
        ),

        "missing_values": int(
            df.isnull()
            .sum()
            .sum()
        ),

        "duplicate_rows": int(
            df.duplicated()
            .sum()
        ),

        "missing_by_column": (
            df.isnull()
            .sum()
            .to_dict()
        ),

        "data_types": (
            df.dtypes
            .astype(str)
            .to_dict()
        )
    }



@app.post("/copilot")
def copilot(question: str):

    current = get_current_file()

    if current is None:
        return {"error": "No data has been uploaded yet."}

    # Load uploaded file
    if current.endswith(".csv"):
        df = pd.read_csv(current)
    else:
        df = pd.read_excel(current)

    # Calculate sales
    if "Price" in df.columns and "Quantity" in df.columns:
        df["Sales"] = df["Price"] * df["Quantity"]

    # Convert dates
    if "Date" in df.columns:
        df["Date"] = pd.to_datetime(df["Date"], errors="coerce")

    data_summary = {}

    # Total quantity
    if "Quantity" in df.columns:
        data_summary["total_quantity"] = int(df["Quantity"].sum())

    # Total sales
    if "Sales" in df.columns:
        data_summary["total_sales"] = float(df["Sales"].sum())

    # Average price
    if "Price" in df.columns:
        data_summary["average_price"] = float(df["Price"].mean())

    # Quantity by product
    if "Product" in df.columns and "Quantity" in df.columns:

        quantity_by_product = df.groupby("Product")["Quantity"].sum()

        data_summary["quantity_by_product"] = quantity_by_product.to_dict()

        data_summary["best_selling_product"] = (
            quantity_by_product.idxmax()
        )

        data_summary["best_selling_quantity"] = int(
            quantity_by_product.max()
        )

    # Revenue by product
    if "Product" in df.columns and "Sales" in df.columns:

        sales_by_product = df.groupby("Product")["Sales"].sum()

        data_summary["sales_by_product"] = sales_by_product.to_dict()

        data_summary["highest_revenue_product"] = (
            sales_by_product.idxmax()
        )

        data_summary["highest_revenue_amount"] = float(
            sales_by_product.max()
        )

        data_summary["lowest_revenue_product"] = (
            sales_by_product.idxmin()
        )

        data_summary["lowest_revenue_amount"] = float(
            sales_by_product.min()
        )

    # Sales by month
    if "Date" in df.columns and "Sales" in df.columns:

        df["Month"] = df["Date"].dt.strftime("%B %Y")

        monthly_sales = (
            df.dropna(subset=["Date"])
            .groupby("Month")["Sales"]
            .sum()
        )

        data_summary["sales_by_month"] = (
            monthly_sales.to_dict()
        )

    question_lower = question.lower().strip()

    def reply(answer, calculation):
        # "calculation" tells the user how the number was produced (traceability)
        return {
            "question": question,
            "answer": answer,
            "calculation": calculation,
            "source": "rule",
        }

    def missing(what):
        return reply(
            f"I can't answer that because your data has no {what}.",
            f"Needed {what}, which was not found in the uploaded file.",
        )

    def has_any(words):
        return any(word in question_lower for word in words)

    quantity_by_product = data_summary.get("quantity_by_product", {})
    sales_by_product = data_summary.get("sales_by_product", {})

    # Find a product named in the question (longest name first, so
    # "Shirt XL" wins over "Shirt")
    product = None
    for name in sorted(
        set(quantity_by_product) | set(sales_by_product),
        key=lambda n: len(str(n)),
        reverse=True,
    ):
        if str(name).lower() in question_lower:
            product = name
            break

    # Which measure is the user asking about?
    asks_quantity = has_any(
        ["quantity", "units", "unit ", "pieces", "how many", "items sold"]
    )
    asks_money = has_any(
        ["sales", "revenue", "money", "made", "earn", "generate",
         "income", "how much did i sell", "rs.", "pkr"]
    )
    asks_percent = has_any(["percent", "%", "share", "proportion"])

    # 1. Percentage share of one product (quantity or sales)
    if asks_percent and product is not None:

        if asks_money and not asks_quantity:
            if product not in sales_by_product or not data_summary.get("total_sales"):
                return missing("Price and Quantity columns to calculate sales")
            amount = sales_by_product[product]
            total = data_summary["total_sales"]
            return reply(
                f"{product} contributed {amount / total * 100:.2f}% "
                f"of your total sales.",
                f"Sales of {product} (Rs. {amount:,.0f}) / total sales "
                f"(Rs. {total:,.0f}) x 100, where sales = Price x Quantity.",
            )

        if product not in quantity_by_product or not data_summary.get("total_quantity"):
            return missing("Quantity column")
        quantity = quantity_by_product[product]
        total = data_summary["total_quantity"]
        return reply(
            f"{product} contributed {quantity / total * 100:.2f}% "
            f"of your total quantity sold.",
            f"Units of {product} ({int(quantity)}) / total units "
            f"({total}) x 100.",
        )

    # 2. Sales for a specific month
    if has_any(["sell", "sold", "sales", "revenue"]):
        for month, amount in data_summary.get("sales_by_month", {}).items():
            if month.lower() in question_lower:
                return reply(
                    f"Your total sales for {month} were Rs. {amount:,.0f}.",
                    f"Sum of Price x Quantity for all rows dated in {month}.",
                )

    # 3. A question about one specific product
    if product is not None:

        if asks_quantity or not asks_money:
            if product in quantity_by_product:
                quantity = quantity_by_product[product]
                return reply(
                    f"You sold {int(quantity)} units of {product}.",
                    f"Sum of Quantity for rows where Product = {product}.",
                )

        if product in sales_by_product:
            amount = sales_by_product[product]
            return reply(
                f"{product} made Rs. {amount:,.0f} in sales.",
                f"Sum of Price x Quantity for rows where Product = {product}.",
            )

        return missing("Quantity or Price column for products")

    # 4. Average price
    if has_any(["average price", "average cost", "avg price", "mean price"]):
        if "average_price" not in data_summary:
            return missing("Price column")
        return reply(
            f"The average price is Rs. {data_summary['average_price']:,.2f}.",
            "Mean of the Price column across all rows.",
        )

    # 5. Lowest revenue product
    if has_any(["lowest revenue", "least revenue", "lowest sales",
                "least sales", "least money", "worst selling",
                "worst-selling"]):
        if "lowest_revenue_product" not in data_summary:
            return missing("Product, Price and Quantity columns")
        return reply(
            f"{data_summary['lowest_revenue_product']} had the lowest sales "
            f"revenue, with Rs. {data_summary['lowest_revenue_amount']:,.0f}.",
            "Sales (Price x Quantity) summed per product; smallest total.",
        )

    # 6. Highest revenue product
    if has_any(["most money", "most revenue", "highest revenue",
                "made the most", "highest sales", "most sales"]):
        if "highest_revenue_product" not in data_summary:
            return missing("Product, Price and Quantity columns")
        return reply(
            f"{data_summary['highest_revenue_product']} made the most money, "
            f"with Rs. {data_summary['highest_revenue_amount']:,.0f} in sales.",
            "Sales (Price x Quantity) summed per product; largest total.",
        )

    # 7. Most units sold
    if has_any(["sold the most", "sold most", "most units", "best selling",
                "best-selling", "highest quantity",
                "highest number of units", "most popular"]):
        if "best_selling_product" not in data_summary:
            return missing("Product and Quantity columns")
        return reply(
            f"{data_summary['best_selling_product']} sold the most, with "
            f"{data_summary['best_selling_quantity']} units sold.",
            "Quantity summed per product; largest total.",
        )

    # 8. Total quantity sold
    if has_any(["total quantity", "total units", "quantity sold",
                "how many units did i sell", "total number of units"]):
        if "total_quantity" not in data_summary:
            return missing("Quantity column")
        return reply(
            f"You sold a total of {data_summary['total_quantity']} units.",
            "Sum of the Quantity column across all rows.",
        )

    # 9. Total sales
    if has_any(["total sales", "total revenue", "how much did i sell",
                "total income"]):
        if "total_sales" not in data_summary:
            return missing("Price and Quantity columns to calculate sales")
        return reply(
            f"Your total sales are Rs. {data_summary['total_sales']:,.0f}.",
            "Sum of Price x Quantity across all rows.",
        )

    # 10. Other questions -> local LLM through Ollama
    prompt = f"""
You are Hisaab, a business data assistant.

Answer the user's question using ONLY the business data below.

Business data:
{data_summary}

Rules:
- Use PKR/Rs. for money.
- Do not invent numbers.
- Do not confuse quantity with sales amount.
- Keep the answer short.
- If the information is not available, say so.

User question:
{question}
"""

    try:
        response = chat(
            model=LLM_MODEL,
            messages=[
                {
                    "role": "user",
                    "content": prompt
                }
            ]
        )
        answer = response["message"]["content"]

    except Exception as error:
        return {
            "question": question,
            "answer": (
                "The AI assistant is not available right now. "
                f"Make sure Ollama is running and the model '{LLM_MODEL}' "
                f"is installed (ollama pull {LLM_MODEL})."
            ),
            "calculation": None,
            "source": "error",
            "detail": str(error),
        }

    return {
        "question": question,
        "answer": answer,
        "calculation": "Answered by the AI model from the data summary; "
                       "not checked by a rule.",
        "source": "llm",
    }
