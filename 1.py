from flask import app, request, jsonify
from decimal import Decimal, InvalidOperation 

@app.route('/api/products', methods=['POST'])
def create_product():
    data = request.json
    if not data:
        return jsonify({"error": "No JSON payload provided"}), 400

    #  Check for required fields
    required_fields = ['name', 'sku', 'price', 'warehouse_id', 'initial_quantity']
    missing_fields = [field for field in required_fields if field not in data]
    if missing_fields:
        return jsonify({"error": f"Missing required fields: {', '.join(missing_fields)}"}), 400

    # Get and type-check data
    try:
        name = str(data['name'])
        sku = str(data['sku'])
        price = Decimal(data['price']) # Use Decimal for money
        warehouse_id = int(data['warehouse_id'])
        quantity = int(data['initial_quantity'])

        if price <= 0 or quantity < 0:
            return jsonify({"error": "Price must be positive and quantity cannot be negative"}), 400

    except (ValueError, TypeError, InvalidOperation):
        return jsonify({"error": "Invalid data type for price, warehouse_id, or quantity"}), 400
    except Exception as e:
         return jsonify({"error": f"Invalid input: {str(e)}"}), 400


    try:
        # Check for unique SKU
        existing_product = Product.query.filter_by(sku=sku).first()
        if existing_product:
            return jsonify({"error": f"SKU '{sku}' already exists"}), 409 # 409 Conflict

        # This assumes the Product model itself does not store a single warehouse.
        product = Product(
            name=name,
            sku=sku,
            price=price
        )
        db.session.add(product)
        
        # db.session.flush() sends the SQL to the DB and populates the
        db.session.flush()

        # 5. Create initial inventory
        inventory = Inventory(
            product_id=product.id, 
            warehouse_id=warehouse_id,
            quantity=quantity
        )
        db.session.add(inventory)

        # Both product and inventory are created or neither is.
        db.session.commit()
        
        return jsonify({
            "message": "Product created successfully", 
            "product_id": product.id
        }), 201 # 201 Created

    except Exception as e:
        # 7. Error Handling: If anything fails, roll back the entire transaction
        db.session.rollback()
        return jsonify({"error": "Failed to create product", "details": str(e)}), 500