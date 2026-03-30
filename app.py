import os
import json
import datetime
from flask import Flask, render_template, request, redirect, url_for, flash, session, jsonify
from models import db, User, Product, Category, Supplier, Sale, SaleItem, Purchase, PurchaseItem, StockAlert, ActivityLog, WishlistItem
from sqlalchemy import desc
from functools import wraps
from dotenv import load_dotenv

load_dotenv()

app = Flask(__name__)
app.secret_key = os.getenv('SECRET_KEY', 'default_secret')

# Database Configuration
db_user = os.getenv('DB_USER', 'root')
db_pass = os.getenv('DB_PASSWORD', '')
db_host = os.getenv('DB_HOST', 'localhost')
db_port = os.getenv('DB_PORT', '3306')
db_name = os.getenv('DB_NAME', 'inventory_db')
app.config['SQLALCHEMY_DATABASE_URI'] = f"mysql+pymysql://{db_user}:{db_pass}@{db_host}:{db_port}/{db_name}"
app.config['SQLALCHEMY_TRACK_MODIFICATIONS'] = False

db.init_app(app)

# Authentication Decorators
def login_required(f):
    @wraps(f)
    def decorated_function(*args, **kwargs):
        if 'user_id' not in session:
            flash('Please log in to access this page.', 'error')
            return redirect(url_for('login'))
        return f(*args, **kwargs)
    return decorated_function

def admin_required(f):
    @wraps(f)
    def decorated_function(*args, **kwargs):
        if session.get('role') != 'admin':
            flash('Admin access required!', 'error')
            return redirect(url_for('products'))
        return f(*args, **kwargs)
    return decorated_function

# Helper for Logging
def log_activity(action):
    if 'user_id' in session:
        log = ActivityLog(user_id=session['user_id'], action=action)
        db.session.add(log)
        db.session.commit()

# --- Authentication Routes ---

@app.route('/login', methods=['GET', 'POST'])
def login():
    if request.method == 'POST':
        email = request.form.get('email')
        password = request.form.get('password')
        user = User.query.filter_by(email=email).first()
        
        if user and user.check_password(password):
            session['user_id'] = user.id
            session['name'] = user.name
            session['role'] = user.role
            log_activity(f"User logged in: {user.name}")
            return redirect(url_for('products')) # Redirect to Products first
        
        flash('Invalid email or password', 'error')
    return render_template('login.html')

@app.route('/signup', methods=['GET', 'POST'])
def signup():
    if request.method == 'POST':
        name = request.form.get('name')
        email = request.form.get('email')
        password = request.form.get('password')
        
        if User.query.filter_by(email=email).first():
            flash('Email already registered!', 'error')
            return redirect(url_for('signup'))
        
        new_user = User(name=name, email=email, role='staff')
        new_user.set_password(password)
        db.session.add(new_user)
        db.session.commit()
        
        flash('Account created successfully! Please login.', 'success')
        return redirect(url_for('login'))
    return render_template('signup.html')

@app.route('/logout', methods=['POST'])
def logout():
    log_activity(f"User logged out: {session.get('name')}")
    session.clear()
    return redirect(url_for('login'))

# --- Page Routes ---

@app.route('/')
@login_required
def dashboard():
    if session.get('role') != 'admin':
        return redirect(url_for('products'))
        
    total_products = Product.query.count()
    low_stock = Product.query.filter(Product.quantity < 10).count()
    recent_sales = Sale.query.order_by(desc(Sale.date)).limit(5).count()
    
    # Trend Data
    thirty_days_ago = datetime.datetime.now(datetime.timezone.utc) - datetime.timedelta(days=30)
    sales = Sale.query.filter(Sale.date >= thirty_days_ago).all()
    trend_dict = {}
    for s in sales:
        date_str = s.date.strftime('%Y-%m-%d')
        trend_dict[date_str] = trend_dict.get(date_str, 0) + float(s.total_amount)
    
    trend_data = [{'name': k, 'sales': v} for k, v in sorted(trend_dict.items())]
    
    stats = {
        'total_products': total_products,
        'low_stock_alerts': low_stock,
        'recent_sales': recent_sales
    }
    return render_template('dashboard.html', stats=stats, trend_data=trend_data)

@app.route('/products')
@login_required
def products():
    all_products = Product.query.all()
    categories = Category.query.all()
    suppliers = Supplier.query.all()
    # Check what's in whistleblower
    wishlist_ids = [w.product_id for w in WishlistItem.query.filter_by(user_id=session['user_id']).all()]
    return render_template('products.html', products=all_products, categories=categories, suppliers=suppliers, wishlist_ids=wishlist_ids)

@app.route('/sales')
@login_required
def sales():
    # This is the "My Orders" page for staff/admin to create a new sale
    all_products = Product.query.all()
    
    # Calculate user stats for the portal view
    user_id = session['user_id']
    total_orders = Sale.query.filter_by(user_id=user_id).count()
    pending_orders = Sale.query.filter_by(user_id=user_id, status='Pending').count()
    completed_orders = Sale.query.filter_by(user_id=user_id, status='Completed').count()
    wishlist_count = WishlistItem.query.filter_by(user_id=user_id).count()
    
    user_stats = {
        'total': total_orders,
        'pending': pending_orders,
        'completed': completed_orders,
        'wishlist': wishlist_count
    }
    
    return render_template('sales.html', products=all_products, user_stats=user_stats)

@app.route('/invoice/<int:id>')
@login_required
def invoice(id):
    sale = Sale.query.get_or_404(id)
    # Check if user is allowed to see this invoice
    if session.get('role') != 'admin' and sale.user_id != session['user_id']:
        flash('Unauthorized access to invoice.', 'error')
        return redirect(url_for('products'))
    return render_template('invoice.html', sale=sale)

@app.route('/categories')
@login_required
def categories():
    all_cats = Category.query.all()
    return render_template('categories.html', categories=all_cats)

@app.route('/history')
@login_required
@admin_required
def sales_history():
    all_sales = Sale.query.order_by(desc(Sale.date)).limit(100).all()
    return render_template('history.html', sales=all_sales)

@app.route('/purchases')
@login_required
@admin_required
def purchases():
    all_purchases = Purchase.query.order_by(desc(Purchase.date)).limit(100).all()
    return render_template('purchases.html', purchases=all_purchases)

@app.route('/alerts')
@login_required
@admin_required
def stock_alerts():
    # Directly fetch products with quantity below threshold (10)
    alerts = []
    low_stock = Product.query.filter(Product.quantity < 10).all()
    for p in low_stock:
        alerts.append({'product': p, 'threshold': 10})
    return render_template('alerts.html', alerts=alerts)

@app.route('/logs')
@login_required
@admin_required
def activity_logs():
    all_logs = ActivityLog.query.order_by(desc(ActivityLog.timestamp)).limit(200).all()
    return render_template('logs.html', logs=all_logs)

@app.route('/suppliers')
@login_required
@admin_required
def suppliers():
    all_sups = Supplier.query.all()
    return render_template('suppliers.html', suppliers=all_sups)

@app.route('/users')
@login_required
@admin_required
def users():
    all_users = User.query.all()
    return render_template('users.html', users=all_users)

# --- Data Actions (POST) ---

@app.route('/products/add', methods=['POST'])
@login_required
@admin_required
def add_product():
    try:
        new_p = Product(
            name=request.form['name'],
            description=request.form.get('description', ''),
            price=request.form['price'],
            quantity=request.form['quantity'],
            category_id=request.form.get('category_id') or None,
            supplier_id=request.form.get('supplier_id') or None
        )
        db.session.add(new_p)
        db.session.commit()
        log_activity(f"Added product: {new_p.name}")
        flash('Product added successfully!', 'success')
    except Exception as e:
        db.session.rollback()
        flash(f'Error: {str(e)}', 'error')
    return redirect(url_for('products'))

@app.route('/products/edit/<int:id>', methods=['POST'])
@login_required
@admin_required
def edit_product(id):
    p = Product.query.get_or_404(id)
    try:
        p.name = request.form['name']
        p.description = request.form.get('description', '')
        p.price = request.form['price']
        p.quantity = request.form['quantity']
        p.category_id = request.form.get('category_id') or None
        p.supplier_id = request.form.get('supplier_id') or None
        db.session.commit()
        log_activity(f"Updated product: {p.name}")
        flash('Product updated successfully!', 'success')
    except Exception as e:
        db.session.rollback()
        flash(f'Error: {str(e)}', 'error')
    return redirect(url_for('products'))

@app.route('/products/delete/<int:id>', methods=['POST'])
@login_required
@admin_required
def delete_product(id):
    p = Product.query.get_or_404(id)
    try:
        name = p.name
        db.session.delete(p)
        db.session.commit()
        log_activity(f"Deleted product: {name}")
        flash('Product deleted successfully!', 'success')
    except Exception as e:
        db.session.rollback()
        flash(f'Error: {str(e)}', 'error')
    return redirect(url_for('products'))

@app.route('/process-sale', methods=['POST'])
@login_required
def process_sale():
    cart_data = request.form.get('cart_data')
    if not cart_data:
        flash('Cart is empty!', 'error')
        return redirect(url_for('sales'))
    
    try:
        cart = json.loads(cart_data)
        total_amount = 0
        sale = Sale(user_id=session['user_id'], total_amount=0, status='Completed')
        db.session.add(sale)
        db.session.flush() # get sale.id
        
        for item in cart:
            product = Product.query.get(item['id'])
            if not product or product.quantity < item['quantity']:
                raise ValueError(f"Issue with product: {product.name if product else 'Unknown'}")
                
            product.quantity -= item['quantity']
            item_price = product.price
            total_amount += float(item_price) * int(item['quantity'])
            
            sale_item = SaleItem(
                sale_id=sale.id,
                product_id=product.id,
                quantity=item['quantity'],
                price=item_price
            )
            db.session.add(sale_item)
            
        sale.total_amount = total_amount
        db.session.commit()
        log_activity(f"Completed sale: ORD-{sale.id} for ${total_amount:.2f}")
        flash('Sale completed successfully!', 'success')
        return redirect(url_for('invoice', id=sale.id)) # Redirect to invoice
    except Exception as e:
        db.session.rollback()
        flash(f'Error: {str(e)}', 'error')
    
    return redirect(url_for('sales'))

@app.route('/wishlist/add/<int:id>', methods=['POST'])
@login_required
def add_to_wishlist(id):
    if not WishlistItem.query.filter_by(user_id=session['user_id'], product_id=id).first():
        item = WishlistItem(user_id=session['user_id'], product_id=id)
        db.session.add(item)
        db.session.commit()
        flash('Added to wishlist!', 'success')
    return redirect(request.referrer or url_for('products'))

@app.route('/wishlist/remove/<int:id>', methods=['POST'])
@login_required
def remove_from_wishlist(id):
    item = WishlistItem.query.filter_by(user_id=session['user_id'], product_id=id).first()
    if item:
        db.session.delete(item)
        db.session.commit()
        flash('Removed from wishlist.', 'success')
    return redirect(request.referrer or url_for('products'))

@app.route('/categories/add', methods=['POST'])
@login_required
@admin_required
def add_category():
    name = request.form.get('name')
    if name:
        new_cat = Category(name=name)
        db.session.add(new_cat)
        db.session.commit()
        log_activity(f"Added category: {name}")
        flash('Category added!', 'success')
    return redirect(url_for('categories'))

@app.route('/suppliers/add', methods=['POST'])
@login_required
@admin_required
def add_supplier():
    try:
        new_sup = Supplier(
            name=request.form['name'],
            contact=request.form.get('contact'),
            email=request.form.get('email'),
            address=request.form.get('address')
        )
        db.session.add(new_sup)
        db.session.commit()
        log_activity(f"Added supplier: {new_sup.name}")
        flash('Supplier added!', 'success')
    except Exception as e:
        db.session.rollback()
        flash(f'Error: {str(e)}', 'error')
    return redirect(url_for('suppliers'))

@app.route('/users/add', methods=['POST'])
@login_required
@admin_required
def add_user():
    try:
        email = request.form['email']
        if User.query.filter_by(email=email).first():
            flash('Email already registered!', 'error')
            return redirect(url_for('users'))
        
        new_u = User(
            name=request.form['name'],
            email=email,
            role=request.form['role']
        )
        new_u.set_password(request.form['password'])
        db.session.add(new_u)
        db.session.commit()
        log_activity(f"Created new user: {new_u.name} ({new_u.role})")
        flash('User account created!', 'success')
    except Exception as e:
        db.session.rollback()
        flash(f'Error: {str(e)}', 'error')
    return redirect(url_for('users'))

if __name__ == '__main__':
    with app.app_context():
        db.create_all()
        # Simple migration for 'status' column if it doesn't exist
        try:
            from sqlalchemy import text
            db.session.execute(text("ALTER TABLE sales ADD COLUMN status VARCHAR(20) DEFAULT 'Completed'"))
            db.session.commit()
        except:
            db.session.rollback()
    app.run(debug=True, port=3001)
