import os
import decimal
from flask import Flask, jsonify
import psycopg2
import psycopg2.extras 

app = Flask(__name__)


def get_db_connection():
    try:
        conn = psycopg2.connect(
            host="localhost",
            database="inventory_db",
            user="postgres",
            password="1234"
        )
        return conn, conn.cursor(cursor_factory=psycopg2.extras.DictCursor)
    except psycopg2.Error as e:
        print(f"Error: Unable to connect to the database. {e}")
        return None, None

def json_serial(obj):
    """JSON serializer for objects not serializable by default json code"""
    if isinstance(obj, decimal.Decimal):
        return float(obj)
    raise TypeError ("Type %s not serializable" % type(obj))


@app.route('/api/companies/<int:company_id>/alerts/low-stock', methods=['GET'])
def get_low_stock_alerts(company_id):


    # ----------------------------------------------------------------------
    # assumptions (per requirements)
    # ----------------------------------------------------------------------
    # 1. "recent sales activity": we define "recent" as the past 30 days.
    # 2. "low stock threshold": we use the `low_stock_threshold` column
    #    from the `inventory` table, assuming it correctly reflects
    #    the varied threshold by product type.
    # 3. "supplier information": we fetch the "preferred" supplier, which
    #    we define as the one with the lowest `supplier_cost` in the
    #    `product_suppliers` table.
    # 4. "days until stockout": we calculate this as:
    #    `current_stock / sales_velocity`, where
    #    `sales_velocity` = (total units sold in last 30 days) / 30.
    # 5. "sales activity": we identify sales by looking for
    #    `reason = 'sale'` in the `inventory_logs` table.
    # 6. sql dialect: this query is written for postgresql due to its
    #    powerful ctes, `interval` syntax, and `row_number()` function.
    # ----------------------------------------------------------------------

    conn, cursor = get_db_connection()
    if conn is None:
        return jsonify({"error": "Database connection failed"}), 500

    query = """
    WITH 
    
    CompanyWarehouses AS (
        SELECT 
            warehouse_id, 
            name AS warehouse_name
        FROM warehouses
        WHERE company_id = %(company_id)s
    ),

    ProductSalesVelocity AS (
        SELECT
            product_id,
            warehouse_id,
            SUM(-change_amount) AS units_sold_last_30_days,
            (SUM(-change_amount)::numeric / 30.0) AS sales_velocity_per_day
        FROM inventory_logs
        WHERE
            changed_at >= (CURRENT_TIMESTAMP - INTERVAL '30 days')
            AND reason = 'Sale'
            AND change_amount < 0
            AND warehouse_id IN (SELECT warehouse_id FROM CompanyWarehouses)
        GROUP BY product_id, warehouse_id
        HAVING SUM(-change_amount) > 0
    ),
    
    PreferredSupplier AS (
        SELECT
            ps.product_id,
            s.supplier_id,
            s.name AS supplier_name,
            s.contact_email,
            ROW_NUMBER() OVER(
                PARTITION BY ps.product_id 
                ORDER BY ps.supplier_cost ASC, s.supplier_id ASC
            ) as supplier_rank
        FROM product_suppliers ps
        JOIN suppliers s ON ps.supplier_id = s.supplier_id
    )

    SELECT
        p.product_id,
        p.name AS product_name,
        p.sku,
        w.warehouse_id,
        w.warehouse_name,
        i.quantity AS current_stock,
        i.low_stock_threshold AS threshold,
        
        ROUND(i.quantity / v.sales_velocity_per_day, 0) AS days_until_stockout,
        
        s.supplier_id,
        s.supplier_name,
        s.contact_email
        
    FROM inventory i
    
    JOIN CompanyWarehouses w ON i.warehouse_id = w.warehouse_id
    
    JOIN products p ON i.product_id = p.product_id
    
    JOIN ProductSalesVelocity v ON i.product_id = v.product_id AND i.warehouse_id = v.warehouse_id
    
    LEFT JOIN PreferredSupplier s ON p.product_id = s.product_id AND s.supplier_rank = 1
    
    WHERE
        i.quantity <= i.low_stock_threshold;
    """

    alerts = []
    try:
        cursor.execute(query, {"company_id": company_id})
        rows = cursor.fetchall()
        
        for row in rows:
            alerts.append({
                "product_id": row["product_id"],
                "product_name": row["product_name"],
                "sku": row["sku"],
                "warehouse_id": row["warehouse_id"],
                "warehouse_name": row["warehouse_name"],
                "current_stock": row["current_stock"],
                "threshold": row["threshold"],
                "days_until_stockout": int(row["days_until_stockout"]),
                "supplier": {
                    "id": row["supplier_id"],
                    "name": row["supplier_name"],
                    "contact_email": row["contact_email"]
                } if row["supplier_id"] else None 
            })
    # handling edge cases and errors
    except psycopg2.Error as e:
        print(f"Error during query execution: {e}")
        return jsonify({"error": "An internal server error occurred"}), 500
    except Exception as e:
        print(f"An unexpected error occurred: {e}")
        return jsonify({"error": "An unexpected server error occurred"}), 500
    finally:
        cursor.close()
        conn.close()


    response = {
        "alerts": alerts,
        "total_alerts": len(alerts)
    }
    
    return jsonify(response)


if __name__ == '__main__':

    app.run(debug=True, port=5000)