import os
from flask import Flask, render_template, request, jsonify, redirect, url_for
from flask_sqlalchemy import SQLAlchemy
from flask_login import LoginManager, UserMixin, login_user, logout_user, login_required, current_user
from werkzeug.security import generate_password_hash, check_password_hash
from datetime import datetime, timedelta
import os

app = Flask(__name__)
app.config['SECRET_KEY'] = os.environ.get('SECRET_KEY', 'dev-secret-key-change-in-production')
app.config['SQLALCHEMY_DATABASE_URI'] = os.environ.get('DATABASE_URL', 'sqlite:///cryptocrest.db')
app.config['SQLALCHEMY_TRACK_MODIFICATIONS'] = False

db = SQLAlchemy(app)
login_manager = LoginManager(app)
login_manager.login_view = 'auth'
login_manager.login_message_category = 'info'

# Database Models
class User(UserMixin, db.Model):
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(100), nullable=False)
    phone = db.Column(db.String(20), unique=True, nullable=False)
    password_hash = db.Column(db.String(200), nullable=False)
    balance = db.Column(db.Float, default=0.0)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    
    def set_password(self, password):
        self.password_hash = generate_password_hash(password)
    
    def check_password(self, password):
        return check_password_hash(self.password_hash, password)

class Investment(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    product_name = db.Column(db.String(100), nullable=False)
    amount = db.Column(db.Float, nullable=False)
    payment_phone = db.Column(db.String(20), nullable=False)
    destination_phone = db.Column(db.String(20), nullable=False, default='0741212804')
    status = db.Column(db.String(20), default='Active')
    mpesa_receipt = db.Column(db.String(50))
    daily_profit = db.Column(db.Float, default=0.0)
    last_profit_collection = db.Column(db.DateTime)
    total_profits_earned = db.Column(db.Float, default=0.0)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

class ProfitCollection(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    investment_id = db.Column(db.Integer, db.ForeignKey('investment.id'), nullable=False)
    amount = db.Column(db.Float, nullable=False)
    collection_date = db.Column(db.DateTime, default=datetime.utcnow)

class Product(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(100), nullable=False)
    price = db.Column(db.Float, nullable=False)
    description = db.Column(db.Text, nullable=False)
    image_icon = db.Column(db.String(50), default='fas fa-server')
    image_filename = db.Column(db.String(100), default='default.jpg')  # Add this line
    daily_profit_rate = db.Column(db.Float, default=0.2)

@login_manager.user_loader
def load_user(user_id):
    return db.session.get(User, int(user_id))

def calculate_available_profits(investment):
    if not investment.last_profit_collection:
        start_date = investment.created_at
    else:
        start_date = investment.last_profit_collection
    
    days_passed = (datetime.utcnow() - start_date).days
    
    if days_passed < 1:
        return 0.0
    
    available_profits = investment.daily_profit * days_passed
    return available_profits

@app.route('/')
def index():
    if current_user.is_authenticated:
        return redirect(url_for('invest'))
    return redirect(url_for('auth'))

@app.route('/auth', methods=['GET', 'POST'])
def auth():
    if current_user.is_authenticated:
        return redirect(url_for('invest'))
    
    if request.method == 'POST':
        action = request.form.get('action')
        
        if action == 'login':
            phone = request.form.get('phone')
            password = request.form.get('password')
            
            user = User.query.filter_by(phone=phone).first()
            if user and user.check_password(password):
                login_user(user)
                return jsonify({'success': True, 'redirect': url_for('invest')})
            else:
                return jsonify({'success': False, 'message': 'Invalid phone number or password'})
        
        elif action == 'signup':
            name = request.form.get('name')
            phone = request.form.get('phone')
            password = request.form.get('password')
            confirm_password = request.form.get('confirm_password')
            
            if password != confirm_password:
                return jsonify({'success': False, 'message': 'Passwords do not match'})
            
            if User.query.filter_by(phone=phone).first():
                return jsonify({'success': False, 'message': 'Phone number already registered'})
            
            user = User(name=name, phone=phone)
            user.set_password(password)
            
            db.session.add(user)
            db.session.commit()
            
            login_user(user)
            return jsonify({'success': True, 'redirect': url_for('invest')})
    
    return render_template('auth.html')

@app.route('/invest')
@login_required
def invest():
    products = Product.query.all()
    return render_template('invest.html', products=products)

@app.route('/investments')
@login_required
def investments():
    user_investments = Investment.query.filter_by(user_id=current_user.id).order_by(Investment.created_at.desc()).all()
    
    investments_data = []
    for investment in user_investments:
        available_profits = calculate_available_profits(investment)
        investments_data.append({
            'investment': investment,
            'available_profits': available_profits
        })
    
    return render_template('investments.html', investments_data=investments_data)

@app.route('/collect_profits/<int:investment_id>', methods=['POST'])
@login_required
def collect_profits(investment_id):
    try:
        investment = Investment.query.filter_by(id=investment_id, user_id=current_user.id).first()
        
        if not investment:
            return jsonify({'success': False, 'message': 'Investment not found'})
        
        available_profits = calculate_available_profits(investment)
        
        if available_profits <= 0:
            return jsonify({'success': False, 'message': 'No profits available to collect yet'})
        
        current_user.balance += available_profits
        investment.total_profits_earned += available_profits
        investment.last_profit_collection = datetime.utcnow()
        
        profit_collection = ProfitCollection(
            user_id=current_user.id,
            investment_id=investment.id,
            amount=available_profits
        )
        db.session.add(profit_collection)
        db.session.commit()
        
        return jsonify({
            'success': True,
            'message': f'Successfully collected ${available_profits:.2f} in profits!',
            'new_balance': current_user.balance,
            'collected_amount': available_profits
        })
            
    except Exception as e:
        return jsonify({'success': False, 'message': f'Error: {str(e)}'})

@app.route('/about')
def about():
    return render_template('about.html')

@app.route('/initiate_payment', methods=['POST'])
@login_required
def initiate_payment():
    try:
        data = request.get_json()
        product_name = data.get('product_name')
        amount = data.get('amount')
        payment_phone = data.get('payment_phone')
        
        product = Product.query.filter_by(name=product_name).first()
        daily_profit = amount * product.daily_profit_rate if product else amount * 0.2
        
        investment = Investment(
            user_id=current_user.id,
            product_name=product_name,
            amount=amount,
            payment_phone=payment_phone,
            destination_phone='0741212804',
            status='Active',
            daily_profit=daily_profit
        )
        db.session.add(investment)
        db.session.commit()
        
        return jsonify({
            'success': True,
            'message': 'Payment simulation successful! In real implementation, M-Pesa prompt would be sent.',
            'redirect': url_for('investments')
        })
            
    except Exception as e:
        return jsonify({'success': False, 'message': f'Error: {str(e)}'})

@app.route('/logout')
@login_required
def logout():
    logout_user()
    return redirect(url_for('auth'))



if __name__ == '__main__':
    init_db()
    print("🚀 Starting CryptoCrest server...")
    print("🏢 Official Business: CryptoCrest Investments")
    print("💰 Profit System: 20% daily returns on investments")
    port = int(os.environ.get('PORT', 5000))
    app.run(debug=True, host='0.0.0.0', port=port)