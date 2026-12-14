"""
Hisaab Copilot. Three steps, fastest and most reliable first:

  1. Rules: common questions (totals, best/worst product, customers, % share,
     monthly sales) answered instantly with an exact calculation that names
     the user's real columns, e.g. "Sum of Adad where Cheez = Sugar".
  2. SQL (nl2sql.py): the local model writes a SQL query that is checked
     and run read-only; the answer shows the query and result rows.
  3. Summary fallback: only if no valid query could be made, the model
     answers from a data summary, clearly marked as not verified.

Works on the standardized table from analytics.standardize(), so it handles
any file whose columns were detected, whatever they are called.
"""

import re
from datetime import datetime

import forecasting
import llm
import nl2sql
from llm import LLM_MODEL  # noqa: F401  (kept for older imports)


def build_summary(s):
    f = s.frame
    summary = {}

    if s.has("quantity"):
        summary["total_quantity"] = int(f["quantity"].sum())
    if s.has("revenue"):
        summary["total_sales"] = float(f["revenue"].sum())
    if s.has("unit_price"):
        summary["average_price"] = float(f["unit_price"].mean())

    if s.has("product", "quantity"):
        qty = f.groupby("product")["quantity"].sum()
        summary["quantity_by_product"] = qty.to_dict()
        if not qty.empty:
            summary["best_selling_product"] = qty.idxmax()
            summary["best_selling_quantity"] = int(qty.max())

    if s.has("product", "revenue"):
        sales = f.groupby("product")["revenue"].sum()
        summary["sales_by_product"] = sales.to_dict()
        if not sales.empty:
            summary["highest_revenue_product"] = sales.idxmax()
            summary["highest_revenue_amount"] = float(sales.max())
            summary["lowest_revenue_product"] = sales.idxmin()
            summary["lowest_revenue_amount"] = float(sales.min())

    if s.has("customer", "revenue"):
        by_customer = f.groupby("customer")["revenue"].sum().sort_values(
            ascending=False
        )
        summary["sales_by_customer"] = by_customer.head(20).to_dict()
        if not by_customer.empty:
            summary["top_customer"] = by_customer.index[0]
            summary["top_customer_amount"] = float(by_customer.iloc[0])

    if s.has("date", "revenue"):
        dated = f.dropna(subset=["date"])
        months = dated.groupby(dated["date"].dt.to_period("M"))["revenue"].sum()
        summary["sales_by_month"] = {
            p.strftime("%B %Y"): float(v) for p, v in months.sort_index().items()
        }

    return summary


def answer(question, s, filter_text=None):
    """
    filter_text: description of the active dashboard filter (e.g.
    "2026-12-01 to 2026-12-05"); answers then cover only those rows and
    say so in their calculation.
    """
    labels = s.labels
    q = question.lower().strip()
    scope = f" Filter: {filter_text}." if filter_text else ""

    if s.frame.empty:
        return {
            "question": question,
            "answer": "No rows match the current filter, so there is "
                      "nothing to answer from. Try a wider date range.",
            "calculation": f"0 rows selected.{scope}",
            "source": "rule",
        }

    summary = build_summary(s)

    product_col = labels.get("product", "Product")
    customer_col = labels.get("customer", "Customer")
    qty_col = labels.get("quantity", "Quantity")
    price_col = labels.get("unit_price", "Price")
    sales_calc = s.revenue_formula or "sales"

    def reply(text, calculation):
        return {
            "question": question,
            "answer": text,
            "calculation": calculation + scope,
            "source": "rule",
        }

    def missing(what):
        return reply(
            f"I can't answer that because your data has no {what}.",
            f"Needed {what}, which was not detected in the uploaded file. "
            "You can fix the column mapping if it exists under another name.",
        )

    def has_any(words):
        return any(word in q for word in words)

    asks_forecast = has_any(["forecast", "predict", "projection", "projected"])
    asks_future = has_any(["next ", "future", "upcoming", "will ", "expected"])
    asks_sales = has_any(["sales", "revenue", "income", "sell", "money"])
    asks_increase = has_any(["increase", "rise", "grow", "go up", "higher"])

    if asks_forecast or (asks_future and asks_sales):
        match = re.search(
            r"\bnext\s+(\d+)\s+(days?|weeks?|months?|years?)\b", q
        )
        if match:
            count, unit = int(match.group(1)), match.group(2)
            if unit.startswith("year"):
                grain, horizon = "month", min(count * 12, 30)
            elif unit.startswith("month"):
                grain, horizon = "month", min(count, 30)
            elif unit.startswith("week"):
                grain, horizon = "week", min(count, 30)
            else:
                grain, horizon = "day", min(count, 30)
        elif "year" in q or asks_increase:
            grain, horizon = "month", 12
        elif "month" in q:
            grain, horizon = "month", 1
        elif "week" in q:
            grain, horizon = "week", 1
        else:
            grain, horizon = "day", 7

        try:
            result = forecasting.forecast(
                s, None, "copilot", grain, horizon, "best", filter_text
            )
        except ValueError as error:
            return reply(
                f"I can't forecast sales from this dataset: {error}",
                "Forecasting requires valid date and revenue/amount columns.",
            )

        latest = result["history"][-1]
        latest_amount = latest["actual"]
        period_unit = {"day": "day", "week": "week", "month": "month"}[grain]
        period_label = {"day": "daily", "week": "weekly", "month": "monthly"}[grain]
        periods_text = f"{horizon} {period_unit}{'' if horizon == 1 else 's'}"
        metrics = result["evaluation"]["metrics"]
        chosen = metrics[result["model"]]
        naive = metrics["naive"]
        if chosen["mape"] is None or naive["mape"] is None:
            validation = "MAPE unavailable for the recent validation periods"
        else:
            validation = (
                f"recent one-step MAPE {chosen['mape']}% vs. "
                f"{naive['mape']}% for the naive baseline"
            )
        calculation = (
            f"{result['model_label']} model over {periods_text} ({period_label} periods); "
            f"{validation}. Revenue is based on {sales_calc}."
        )
        if filter_text:
            calculation += f" Filter: {filter_text}."

        if not result["evaluation"]["enough_history"]:
            history_count = len(result["history"])
            history_unit = period_unit if history_count == 1 else f"{period_unit}s"
            answer_text = (
                f"I only have {history_count} {history_unit} of history, which isn't "
                f"enough to reliably say when sales will increase. The naive baseline "
                f"holds the latest period near Rs. {latest_amount:,.0f} per "
                f"{period_unit} for the next {periods_text}. More history would "
                "make this forecast more useful."
            )
        elif asks_increase:
            increases = [
                point for point in result["forecast"]
                if point["value"] > latest_amount
            ]
            if increases:
                first = increases[0]
                projected_date = datetime.strptime(
                    first["period"], "%Y-%m-%d"
                )
                if grain == "month":
                    date_label = projected_date.strftime("%B %Y")
                elif grain == "week":
                    date_label = f"the week of {projected_date.strftime('%d %b %Y')}"
                else:
                    date_label = projected_date.strftime("%d %b %Y")
                answer_text = (
                    f"The {result['model_label']} forecast first rises above the "
                    f"latest period in {date_label}, to about Rs. {first['value']:,.0f} "
                    f"(latest period: Rs. {latest_amount:,.0f})."
                )
            else:
                answer_text = (
                    f"The {result['model_label']} forecast does not rise above the "
                    f"latest period's Rs. {latest_amount:,.0f} within the next "
                    f"{periods_text}."
                )
        else:
            total = sum(point["value"] for point in result["forecast"])
            peak = max(result["forecast"], key=lambda point: point["value"])
            peak_date = datetime.strptime(peak["period"], "%Y-%m-%d")
            peak_label = peak_date.strftime("%B %Y") if grain == "month" else peak_date.strftime("%d %b %Y")
            answer_text = (
                f"Over the next {periods_text}, the forecast totals "
                f"about Rs. {total:,.0f}. The highest projected period is "
                f"{peak_label} at Rs. {peak['value']:,.0f}."
            )

        return {
            "question": question,
            "answer": answer_text,
            "calculation": calculation,
            "source": "forecast",
        }

    qty_by_product = summary.get("quantity_by_product", {})
    sales_by_product = summary.get("sales_by_product", {})

    product = None
    for name in sorted(
        set(qty_by_product) | set(sales_by_product),
        key=lambda n: len(str(n)),
        reverse=True,
    ):
        if str(name).lower() in q:
            product = name
            break

    asks_quantity = has_any(
        ["quantity", "units", "unit ", "pieces", "how many", "items sold"]
    )
    asks_money = has_any(
        ["sales", "revenue", "money", "made", "earn", "generate",
         "income", "how much did i sell", "rs.", "pkr"]
    )
    asks_percent = has_any(["percent", "%", "share", "proportion"])

    # Rules only handle simple questions. Anything that combines conditions
    # ("who buys the most sugar", "sugar sales on 3 Dec", "sales per day")
    # goes to the SQL step, which can filter and group properly.
    asks_customer = has_any(["customer", "client", "party", "buyer", "who ",
                             "whom", "gahak", "grahak"])
    asks_time = has_any(["day", "date", "week", "month", "year", "when",
                         "today", "yesterday", "january", "february", "march",
                         "april", "may ", "june", "july", "august",
                         "september", "october", "november", "december",
                         " jan", " feb", " mar", " apr", " jun", " jul",
                         " aug", " sep", " oct", " nov", " dec"])
    asks_breakdown = has_any(["per ", "each", "every", "by ", "compare",
                              " vs", "versus", "trend", "between", "list",
                              "top ", "show"])

    # 1. Percentage share of one product
    if asks_percent and product is not None and not (asks_customer or asks_time):
        if asks_money and not asks_quantity:
            if product not in sales_by_product or not summary.get("total_sales"):
                return missing("sales amount (or quantity and price)")
            amount = sales_by_product[product]
            total = summary["total_sales"]
            return reply(
                f"{product} contributed {amount / total * 100:.2f}% "
                f"of your total sales.",
                f"Sales of {product} (Rs. {amount:,.0f}) / total sales "
                f"(Rs. {total:,.0f}) x 100, where sales = {sales_calc}.",
            )
        if product not in qty_by_product or not summary.get("total_quantity"):
            return missing("quantity column")
        quantity = qty_by_product[product]
        total = summary["total_quantity"]
        return reply(
            f"{product} contributed {quantity / total * 100:.2f}% "
            f"of your total quantity sold.",
            f"{qty_col} of {product} ({int(quantity)}) / total {qty_col} "
            f"({total}) x 100.",
        )

    # 2. Sales for a specific month
    if (has_any(["sell", "sold", "sales", "revenue"]) and product is None
            and not asks_customer):
        for month, amount in summary.get("sales_by_month", {}).items():
            if month.lower() in q:
                return reply(
                    f"Your total sales for {month} were Rs. {amount:,.0f}.",
                    f"Sum of {sales_calc} for all rows dated in {month}.",
                )

    # 3. One specific product
    if product is not None and not (asks_customer or asks_time or asks_breakdown):
        if (asks_quantity or not asks_money) and product in qty_by_product:
            quantity = qty_by_product[product]
            return reply(
                f"You sold {int(quantity)} units of {product}.",
                f"Sum of {qty_col} for rows where {product_col} = {product}.",
            )
        if product in sales_by_product:
            amount = sales_by_product[product]
            return reply(
                f"{product} made Rs. {amount:,.0f} in sales.",
                f"Sum of {sales_calc} for rows where {product_col} = {product}.",
            )
        return missing("quantity or sales amount for products")

    # 3b. Customers
    if product is None and not asks_time and has_any(["customer", "client", "party", "buyer", "who bought",
                "gahak", "grahak"]):
        if "top_customer" not in summary:
            return missing("customer column with sales amounts")
        ranked = list(summary["sales_by_customer"].items())
        if has_any(["least", "lowest", "smallest", "minimum"]):
            name, amount = ranked[-1]
            return reply(
                f"{name} bought the least, Rs. {amount:,.0f}.",
                f"{sales_calc} summed per {customer_col}; smallest total.",
            )
        if has_any(["top", "list", "best customers", "all customers"]):
            top = ", ".join(
                f"{name} (Rs. {amount:,.0f})" for name, amount in ranked[:5]
            )
            return reply(
                f"Your top customers by sales: {top}.",
                f"{sales_calc} summed per {customer_col}, highest first.",
            )
        return reply(
            f"{summary['top_customer']} bought the most, "
            f"Rs. {summary['top_customer_amount']:,.0f} in total.",
            f"{sales_calc} summed per {customer_col}; largest total.",
        )

    # rules 4-9 only for plain questions without extra conditions
    simple = not (asks_breakdown or asks_time or asks_customer
                  or product is not None)

    # 4. Average price
    if simple and has_any(["average price", "average cost", "avg price", "mean price"]):
        if "average_price" not in summary:
            return missing("price column")
        return reply(
            f"The average price is Rs. {summary['average_price']:,.2f}.",
            f"Mean of {price_col} across all rows.",
        )

    # 5. Lowest revenue product
    if simple and has_any(["lowest revenue", "least revenue", "lowest sales",
                "least sales", "least money", "worst selling",
                "worst-selling"]):
        if "lowest_revenue_product" not in summary:
            return missing("product and sales amount")
        return reply(
            f"{summary['lowest_revenue_product']} had the lowest sales "
            f"revenue, with Rs. {summary['lowest_revenue_amount']:,.0f}.",
            f"{sales_calc} summed per {product_col}; smallest total.",
        )

    # 6. Highest revenue product
    if simple and has_any(["most money", "most revenue", "highest revenue",
                "made the most", "highest sales", "most sales"]):
        if "highest_revenue_product" not in summary:
            return missing("product and sales amount")
        return reply(
            f"{summary['highest_revenue_product']} made the most money, "
            f"with Rs. {summary['highest_revenue_amount']:,.0f} in sales.",
            f"{sales_calc} summed per {product_col}; largest total.",
        )

    # 7. Most units sold
    if simple and has_any(["sold the most", "sold most", "most units", "best selling",
                "best-selling", "highest quantity",
                "highest number of units", "most popular"]):
        if "best_selling_product" not in summary:
            return missing("product and quantity columns")
        return reply(
            f"{summary['best_selling_product']} sold the most, with "
            f"{summary['best_selling_quantity']} units sold.",
            f"{qty_col} summed per {product_col}; largest total.",
        )

    # 8. Total quantity
    if simple and has_any(["total quantity", "total units", "quantity sold",
                "how many units did i sell", "total number of units"]):
        if "total_quantity" not in summary:
            return missing("quantity column")
        return reply(
            f"You sold a total of {summary['total_quantity']} units.",
            f"Sum of {qty_col} across all rows.",
        )

    # 9. Total sales
    if simple and has_any(["total sales", "total revenue", "how much did i sell",
                "total income"]):
        if "total_sales" not in summary:
            return missing("sales amount (or quantity and price)")
        return reply(
            f"Your total sales are Rs. {summary['total_sales']:,.0f}.",
            f"Sum of {sales_calc} across all rows.",
        )

    # 2. Not a rule question: let the model write a checked SQL query
    try:
        result = nl2sql.answer_with_sql(question, s, filter_text)
    except llm.ModelUnavailable as error:
        return {
            "question": question,
            "answer": llm.unavailable_message(),
            "calculation": None,
            "source": "error",
            "detail": str(error),
        }
    if result is not None:
        return result

    # 3. Last resort: answer from the summary, marked as not verified
    return ask_llm(question, summary)


def ask_llm(question, summary):
    prompt = f"""
You are Hisaab, a business data assistant.

Answer the user's question using ONLY the business data below.

Business data:
{summary}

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
        text = llm.chat_text(prompt)
    except llm.ModelUnavailable as error:
        return {
            "question": question,
            "answer": llm.unavailable_message(),
            "calculation": None,
            "source": "error",
            "detail": str(error),
        }

    return {
        "question": question,
        "answer": text,
        "calculation": "Answered by the AI model from the data summary; "
                       "not checked by a rule.",
        "source": "llm",
    }
