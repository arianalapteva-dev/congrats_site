import os
import sqlite3
import uuid
from flask import Flask, render_template, request, redirect, url_for, flash, session, abort
from werkzeug.security import generate_password_hash, check_password_hash

app = Flask(__name__)
app.secret_key = 'super_secret_key_for_practice'
app.config['UPLOAD_FOLDER'] = 'static/uploads'
app.config['MAX_CONTENT_LENGTH'] = 5 * 1024 * 1024  # Лимит 5 МБ
ALLOWED_EXTENSIONS = {'png', 'jpg', 'jpeg', 'webp'}

def get_db():
    conn = sqlite3.connect('database.db')
    conn.row_factory = sqlite3.Row
    return conn

def init_db():
    with get_db() as conn:
        conn.execute('''CREATE TABLE IF NOT EXISTS users (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        username TEXT UNIQUE NOT NULL,
                        password TEXT NOT NULL)''')
        conn.execute('''CREATE TABLE IF NOT EXISTS pages (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        user_id INTEGER NOT NULL,
                        occasion TEXT,
                        recipient TEXT,
                        title TEXT,
                        text TEXT,
                        cover TEXT,
                        slug TEXT UNIQUE,
                        status TEXT DEFAULT 'draft')''')
        conn.execute('''CREATE TABLE IF NOT EXISTS wishes (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        page_id INTEGER NOT NULL,
                        guest_name TEXT,
                        text TEXT,
                        status TEXT DEFAULT 'pending')''')

init_db()

def allowed_file(filename):
    return '.' in filename and filename.rsplit('.', 1)[1].lower() in ALLOWED_EXTENSIONS

@app.route('/')
def index():
    if 'user_id' not in session:
        return redirect(url_for('login'))
    conn = get_db()
    pages = conn.execute('SELECT * FROM pages WHERE user_id = ?', (session['user_id'],)).fetchall()
    return render_template('index.html', pages=pages)

@app.route('/register', methods=['GET', 'POST'])
def register():
    if request.method == 'POST':
        username = request.form['username']
        password = request.form['password']
        hashed_pw = generate_password_hash(password)
        conn = get_db()
        try:
            conn.execute('INSERT INTO users (username, password) VALUES (?, ?)', (username, hashed_pw))
            conn.commit()
            flash('Аккаунт создан! Теперь войдите.')
            return redirect(url_for('login'))
        except sqlite3.IntegrityError:
            flash('Пользователь с таким логином уже существует!')
    return render_template('login.html', register=True)

@app.route('/login', methods=['GET', 'POST'])
def login():
    if request.method == 'POST':
        username = request.form['username']
        password = request.form['password']
        conn = get_db()
        user = conn.execute('SELECT * FROM users WHERE username = ?', (username,)).fetchone()
        if user and check_password_hash(user['password'], password):
            session['user_id'] = user['id']
            return redirect(url_for('index'))
        flash('Неверный логин или пароль')
    return render_template('login.html', register=False)

@app.route('/logout')
def logout():
    session.clear()
    return redirect(url_for('login'))

@app.route('/create', methods=['GET', 'POST'])
def create_page():
    if 'user_id' not in session:
        return redirect(url_for('login'))
    
    if request.method == 'POST':
        occasion = request.form['occasion']
        recipient = request.form['recipient']
        title = request.form['title']
        text = request.form['text']
        file = request.files.get('cover')
        filename = None
        
        if file and file.filename != '':
            if allowed_file(file.filename):
                filename = str(uuid.uuid4()) + '.' + file.filename.rsplit('.', 1)[1].lower()
                file.save(os.path.join(app.config['UPLOAD_FOLDER'], filename))
            else:
                flash('Ошибка: неверный формат файла. Разрешены только JPG, PNG, WEBP.')
                return render_template('create.html', form_data=request.form)

        slug = str(uuid.uuid4())[:8]
        conn = get_db()
        conn.execute('INSERT INTO pages (user_id, occasion, recipient, title, text, cover, slug, status) VALUES (?, ?, ?, ?, ?, ?, ?, ?)',
                     (session['user_id'], occasion, recipient, title, text, filename, slug, 'draft'))
        conn.commit()
        flash('Страница создана как черновик!')
        return redirect(url_for('index'))
        
    return render_template('create.html', form_data={})

@app.route('/publish/<int:page_id>')
def publish(page_id):
    if 'user_id' not in session: return redirect(url_for('login'))
    conn = get_db()
    conn.execute('UPDATE pages SET status = "published" WHERE id = ? AND user_id = ?', (page_id, session['user_id']))
    conn.commit()
    flash('Страница опубликована!')
    return redirect(url_for('index'))

@app.route('/unpublish/<int:page_id>')
def unpublish(page_id):
    if 'user_id' not in session: return redirect(url_for('login'))
    conn = get_db()
    conn.execute('UPDATE pages SET status = "draft" WHERE id = ? AND user_id = ?', (page_id, session['user_id']))
    conn.commit()
    flash('Страница снята с публикации!')
    return redirect(url_for('index'))

@app.route('/p/<slug>', methods=['GET', 'POST'])
def public_page(slug):
    conn = get_db()
    page = conn.execute('SELECT * FROM pages WHERE slug = ?', (slug,)).fetchone()
    
    if not page or page['status'] != 'published':
        abort(404)
        
    if request.method == 'POST':
        guest_name = request.form['guest_name']
        wish_text = request.form['wish_text']
        conn.execute('INSERT INTO wishes (page_id, guest_name, text) VALUES (?, ?, ?)', (page['id'], guest_name, wish_text))
        conn.commit()
        flash('Ваше пожелание отправлено на проверку организатору!')
        return redirect(url_for('public_page', slug=slug))
        
    wishes = conn.execute('SELECT * FROM wishes WHERE page_id = ? AND status = "approved"', (page['id'],)).fetchall()
    return render_template('public.html', page=page, wishes=wishes)

@app.route('/moderate/<int:page_id>')
def moderate(page_id):
    if 'user_id' not in session: return redirect(url_for('login'))
    conn = get_db()
    page = conn.execute('SELECT * FROM pages WHERE id = ? AND user_id = ?', (page_id, session['user_id'])).fetchone()
    if not page: abort(403)
    
    wishes = conn.execute('SELECT * FROM wishes WHERE page_id = ? AND status = "pending"', (page_id,)).fetchall()
    return render_template('moderate.html', page=page, wishes=wishes)

@app.route('/moderate/action/<int:wish_id>/<action>')
def moderate_action(wish_id, action):
    if 'user_id' not in session: return redirect(url_for('login'))
    status = 'approved' if action == 'approve' else 'rejected'
    conn = get_db()
    conn.execute('UPDATE wishes SET status = ? WHERE id = ?', (status, wish_id))
    conn.commit()
    return redirect(request.referrer)

if __name__ == '__main__':
    app.run(debug=True, port=80)
