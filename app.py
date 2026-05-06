from flask import (
    Flask, render_template, request, redirect,
    url_for, session, flash, jsonify, abort
)
from datetime import datetime
from flask_mysqldb import MySQL
from werkzeug.utils import secure_filename
import os


# ----------------------------------------------------
# Flask App Config
# ----------------------------------------------------
app = Flask(__name__)
app.secret_key = "your_secret_key"

# MySQL connection (use environment variables in production)
app.config["MYSQL_HOST"] = "localhost"
app.config["MYSQL_USER"] = "root"
app.config["MYSQL_PASSWORD"] = "porunga291"
app.config["MYSQL_DB"] = "online_shopping_management"

mysql = MySQL(app)

# ----------------------------------------------------
# File Upload Config
# ----------------------------------------------------
UPLOAD_FOLDER = os.path.join(app.root_path, "static", "images", "products")
os.makedirs(UPLOAD_FOLDER, exist_ok=True)
ALLOWED_EXTENSIONS = {"png", "jpg", "jpeg", "gif"}
app.config["UPLOAD_FOLDER"] = UPLOAD_FOLDER


def allowed_file(filename):
    return "." in filename and filename.rsplit(".", 1)[1].lower() in ALLOWED_EXTENSIONS


# ----------------------------------------------------
# Helper Utilities
# ----------------------------------------------------
def find_column_name(table, candidates):
    """Find first existing column name among candidates for a given table."""
    conn = mysql.connection
    import MySQLdb.cursors
    cur = mysql.connection.cursor(MySQLdb.cursors.DictCursor)
    try:
        cur.execute(
            "SELECT COLUMN_NAME FROM INFORMATION_SCHEMA.COLUMNS "
            "WHERE TABLE_SCHEMA=%s AND TABLE_NAME=%s",
            (app.config["MYSQL_DB"], table),
        )
        cols = {r["COLUMN_NAME"] for r in cur.fetchall()}
        for c in candidates:
            if c in cols:
                return c
        return None
    finally:
        cur.close()


def require_seller():
    """Ensure a seller is logged in and approved."""
    if "seller_id" not in session:
        flash("Please login as seller to access this page", "warning")
        return False

    import MySQLdb.cursors
    cur = mysql.connection.cursor(MySQLdb.cursors.DictCursor)
    try:
        cur.execute("SELECT status FROM sellers WHERE seller_id=%s", (session["seller_id"],))
        s = cur.fetchone()
    finally:
        cur.close()

    if not s or s.get("status") != "approved":
        session.pop("seller_id", None)
        session.pop("seller_name", None)
        flash("Seller account not approved or removed", "warning")
        return False
    return True


# ----------------------------------------------------
# AUTH / LOGIN / REGISTER
# ----------------------------------------------------
@app.route("/", methods=["GET", "POST"])
@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        email = request.form.get("email")
        password = request.form.get("password")

        import MySQLdb.cursors
        cur = mysql.connection.cursor(MySQLdb.cursors.DictCursor)
        try:
            # Seller login
            cur.execute("SELECT * FROM sellers WHERE email=%s AND password=%s", (email, password))
            seller = cur.fetchone()
            if seller:
                if seller.get("status") != "approved":
                    flash("Seller account pending approval.", "warning")
                    return render_template("home.html")
                session.clear()
                session["seller_id"] = seller["seller_id"]
                session["seller_name"] = seller.get("seller_name") or seller.get("company_name")
                flash("Seller login successful", "success")
                return redirect(url_for("seller_dashboard"))

            # Customer login
            cur.execute("SELECT * FROM users WHERE email=%s AND pass_word=%s", (email, password))
            user = cur.fetchone()
            if user:
                session.clear()
                session["user_id"] = user["user_id"]
                session["user_name"] = user.get("user_name")
                flash("Login successful!", "success")
                return redirect(url_for("customer_dashboard"))

            flash("Invalid email or password", "danger")
        finally:
            cur.close()
    return render_template("home.html")


# ------------------ USER REGISTER ------------------
@app.route("/user_register", methods=["GET", "POST"])
def register_user():
    if request.method == "POST":
        data = {k: request.form.get(k) for k in
                ["user_name", "email", "pass_word", "phone", "address", "district",
                 "city", "state", "pincode"]}

        if not data["user_name"] or not data["email"] or not data["pass_word"]:
            flash("Please fill required fields", "warning")
            return render_template("user_register.html")

        import MySQLdb.cursors
        cur = mysql.connection.cursor(MySQLdb.cursors.DictCursor)
        try:
            # ✅ Check if user already exists
            cur.execute("SELECT * FROM users WHERE email=%s", (data["email"],))
            existing_user = cur.fetchone()

            if existing_user:
                # ✅ Show alert and redirect to home
                flash("You are already registered.", "danger")
                return redirect(url_for("login"))

            # 🆕 Register new user if not existing
            cur.execute("""
                INSERT INTO users (user_name, email, pass_word, phone, address,
                                   district, city, state, pincode, user_type, created_at)
                VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,NOW())
            """, (data["user_name"], data["email"], data["pass_word"], data["phone"],
                  data["address"], data["district"], data["city"], data["state"],
                  data["pincode"], "customer"))
            mysql.connection.commit()

            flash("Registration successful! Please login to continue.", "success")
            return redirect(url_for("login"))

        except Exception as e:
            mysql.connection.rollback()
            app.logger.error(f"User registration error: {e}")
            flash("Registration failed. Please try again.", "danger")
        finally:
            cur.close()

    return render_template("user_register.html")


@app.route("/logout")
def logout():
    session.clear()
    flash("Logged out successfully!", "info")
    return redirect(url_for("login"))


@app.route("/about")
def about():
    return render_template("description.html")


@app.route("/index")
def index():
    return redirect(url_for("login"))


@app.route("/choose_role", methods=["GET", "POST"])
def choose_role():
    if request.method == "POST":
        role = request.form.get("role")
        if role == "user":
            return redirect(url_for("register_user"))
        if role == "seller":
            return redirect(url_for("seller_register"))
        flash("Please select a role", "warning")
    return render_template("choose_role.html")


# ------------------ SELLER REGISTER ------------------
@app.route("/seller_register", methods=["GET", "POST"])
def seller_register():
    if request.method == "POST":
        data = {k: request.form.get(k) for k in
                ["seller_name", "email", "password", "phone", "company_name",
                 "gst_number", "address", "city", "state", "pincode"]}
        if not data["seller_name"] or not data["email"] or not data["password"]:
            flash("Please fill required fields", "warning")
            return render_template("seller_register.html")

        cur = mysql.connection.cursor()
        try:
            cur.execute(
                """INSERT INTO sellers
                   (seller_name, email, password, phone, company_name, gst_number,
                    address, city, state, pincode, status, registered_at)
                   VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,NOW())""",
                (data["seller_name"], data["email"], data["password"], data["phone"],
                 data["company_name"], data["gst_number"], data["address"], data["city"],
                 data["state"], data["pincode"], "pending")
            )
            mysql.connection.commit()
            flash("Seller registered. Await admin approval.", "info")
            return redirect(url_for("seller_submitted"))
        except Exception as e:
            mysql.connection.rollback()
            app.logger.error(f"Seller registration error: {e}")
            flash("Registration failed.", "danger")
        finally:
            cur.close()
    return render_template("seller_register.html")


@app.route("/seller_submitted")
def seller_submitted():
    return render_template("seller_submitted.html")


# ----------------------------------------------------
# DASHBOARDS
# ----------------------------------------------------
@app.route("/customer/dashboard")
def customer_dashboard():
    if "user_id" not in session:
        flash("Please login to access your dashboard", "warning")
        return redirect(url_for("login"))
    import MySQLdb.cursors
    cur = mysql.connection.cursor(MySQLdb.cursors.DictCursor)
    cur.execute("SELECT * FROM users WHERE user_id=%s", (session["user_id"],))
    user = cur.fetchone()
    cur.close()
    return render_template("customer_dashboard.html", user=user)


@app.route("/seller/dashboard")
def seller_dashboard():
    if not require_seller():
        return redirect(url_for("login"))

    seller_id = session["seller_id"]
    import MySQLdb.cursors
    cur = mysql.connection.cursor(MySQLdb.cursors.DictCursor)
    cur.execute("SELECT * FROM sellers WHERE seller_id=%s", (seller_id,))
    seller = cur.fetchone()
    cur.execute("SELECT COUNT(*) AS cnt FROM products WHERE seller_id=%s", (seller_id,))
    product_count = cur.fetchone().get("cnt", 0)

    status_col = find_column_name("orders", ["order_status", "status", "orderstate"])
    if status_col:
        cur.execute(f"""
            SELECT COUNT(*) AS cnt
            FROM order_items oi
            JOIN orders o ON oi.order_id = o.order_id
            WHERE oi.seller_id=%s AND o.`{status_col}` IN ('processing','pending')
        """, (seller_id,))
    else:
        cur.execute("""
            SELECT COUNT(*) AS cnt
            FROM order_items oi
            JOIN orders o ON oi.order_id = o.order_id
            WHERE oi.seller_id=%s
        """, (seller_id,))
    pending_orders = cur.fetchone().get("cnt", 0)
    cur.close()

    return render_template(
        "seller_dashboard.html",
        seller=seller,
        product_count=product_count,
        pending_orders=pending_orders
    )


# ----------------------------------------------------
# RUN APP
# ----------------------------------------------------
if __name__ == "__main__":
    app.run(debug=True)
