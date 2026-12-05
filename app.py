import os, sqlite3, re, hashlib, io
from datetime import date
from flask import Flask, request, jsonify, render_template, Response
import csv
app=Flask(__name__)
app.config['MAX_CONTENT_LENGTH']=12*1024*1024
DB=os.environ.get('LIFERECEIPT_DB','receipts.db')
def db():
 c=sqlite3.connect(DB);c.row_factory=sqlite3.Row;return c
with db() as c:c.execute('CREATE TABLE IF NOT EXISTS purchases(id INTEGER PRIMARY KEY, merchant TEXT, product TEXT, amount REAL, currency TEXT, purchased TEXT, return_by TEXT, warranty TEXT, refund TEXT, digest TEXT UNIQUE)')
@app.get('/')
def home():return render_template('index.html')
@app.get('/api/items')
def items():
 with db() as c:return jsonify([dict(r) for r in c.execute('SELECT * FROM purchases ORDER BY purchased DESC,id DESC')])
@app.post('/api/scan')
def scan():
 from PIL import Image
 import pytesseract, fitz
 f=request.files['file'];raw=f.read();digest=hashlib.sha256(raw).hexdigest()
 try:
  if raw.startswith(b'%PDF'):
   with fitz.open(stream=raw,filetype='pdf') as doc:
    if len(doc)>20:return jsonify(error='Maximum 20 PDF pages'),400
    text='\n'.join(p.get_text() or pytesseract.image_to_string(Image.open(io.BytesIO(p.get_pixmap(matrix=fitz.Matrix(2,2)).tobytes('png'))),timeout=30) for p in doc)
  else:text=pytesseract.image_to_string(Image.open(io.BytesIO(raw)),timeout=30)
 except Exception:return jsonify(error='Unable to read invoice. Try a clear PDF or image.'),400
 amounts=re.findall(r'(?:grand total|amount paid|total payable|invoice total|net amount|total amount)\s*[:\-]?\s*(?:INR|Rs\.?|₹|USD|\$|EUR|€)?\s*([\d,]+(?:\.\d{2})?)',text,re.I)
 dates=re.findall(r'\b\d{4}-\d{2}-\d{2}\b',text)
 return jsonify(text=text[:30000],digest=digest,amount=amounts[-1].replace(',','') if amounts else '',purchased=dates[0] if dates else '',merchant='',product='')
@app.post('/api/items')
def save():
 d=request.get_json();keys=['merchant','product','amount','currency','purchased','return_by','warranty','refund','digest']
 try:
  d['amount']=float(d['amount']);assert 0<=d['amount']<1e12 and d['merchant'].strip() and d['product'].strip();assert d['currency'] in ['INR','USD','EUR','GBP'];assert d['refund'] in ['None','Pending','Received'];date.fromisoformat(d['purchased'])
  for k in ['return_by','warranty']:
   if d.get(k):date.fromisoformat(d[k])
  with db() as c:
   vals=[d.get(k) or None for k in keys];vals[2]=d['amount']
   if d.get('id'):c.execute('UPDATE purchases SET '+','.join(k+'=?' for k in keys)+' WHERE id=?',vals+[int(d['id'])])
   else:c.execute('INSERT INTO purchases('+','.join(keys)+') VALUES('+','.join('?' for k in keys)+')',vals)
 except sqlite3.IntegrityError:return jsonify(error='This invoice is already saved.'),409
 except (ValueError,KeyError,TypeError,AssertionError):return jsonify(error='Check required fields and dates.'),400
 return jsonify(ok=True)
@app.delete('/api/items/<int:i>')
def delete(i):
 with db() as c:c.execute('DELETE FROM purchases WHERE id=?',(i,))
 return jsonify(ok=True)
@app.get('/api/export')
def export():
 out=io.StringIO();w=csv.writer(out)
 with db() as c:
  cur=c.execute('SELECT merchant,product,amount,currency,purchased,return_by,warranty,refund FROM purchases');w.writerow([x[0] for x in cur.description]);w.writerows([["'"+v if isinstance(v,str) and v.startswith(('=','+','-','@','\t','\r')) else v for v in r] for r in cur])
 return Response(out.getvalue(),mimetype='text/csv',headers={'Content-Disposition':'attachment; filename=purchases.csv'})
