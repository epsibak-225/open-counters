import os, json, sqlite3, secrets, hashlib, uuid
from datetime import datetime, timedelta
from functools import wraps
from flask import Flask, render_template, request, jsonify, redirect, url_for, flash
from dotenv import load_dotenv

load_dotenv()
app = Flask(__name__)
app.secret_key = os.getenv("FLASK_SECRET", "dev-only-change-me")
DB = os.path.join(os.path.dirname(__file__), "open_counter.db")

def db():
    conn = sqlite3.connect(DB)
    conn.row_factory = sqlite3.Row
    return conn

def init_db():
    with db() as c:
        c.executescript("""
        CREATE TABLE IF NOT EXISTS businesses(
          id INTEGER PRIMARY KEY AUTOINCREMENT, slug TEXT UNIQUE, name TEXT, category TEXT,
          description TEXT, hours TEXT, capacity INTEGER DEFAULT 8, policies TEXT,
          created_at TEXT DEFAULT CURRENT_TIMESTAMP
        );
        CREATE TABLE IF NOT EXISTS catalog(
          id INTEGER PRIMARY KEY AUTOINCREMENT, business_slug TEXT, name TEXT, description TEXT,
          price REAL, tags TEXT DEFAULT '', duration INTEGER DEFAULT 0
        );
        CREATE TABLE IF NOT EXISTS orders(
          id INTEGER PRIMARY KEY AUTOINCREMENT, token TEXT UNIQUE, idempotency_key TEXT UNIQUE,
          business_slug TEXT, kind TEXT, customer_request TEXT, item_name TEXT, quantity INTEGER,
          slot TEXT, total REAL, status TEXT DEFAULT 'pending_confirmation',
          owner_status TEXT DEFAULT 'not_required', created_at TEXT DEFAULT CURRENT_TIMESTAMP
        );
        """)
        count = c.execute("SELECT COUNT(*) FROM businesses").fetchone()[0]
        if count == 0:
            c.execute("INSERT INTO businesses(slug,name,category,description,hours,capacity,policies) VALUES(?,?,?,?,?,?,?)",
                ("sunrise-bakery","Sunrise Bakery","Bakery","Freshly baked cakes, cupcakes and pastries.","Mon-Sat 8:00 AM - 7:00 PM",12,"Orders above $100 need owner approval. Changes must be made 2 hours in advance."))
            c.execute("INSERT INTO businesses(slug,name,category,description,hours,capacity,policies) VALUES(?,?,?,?,?,?,?)",
                ("glam-style-salon","Glam & Style Salon","Salon","Hair, skin and beauty services with friendly professionals.","Tue-Sun 9:00 AM - 8:00 PM",6,"Please arrive 10 minutes early. Cancellations are accepted up to 4 hours before booking."))
            bakery = [
                ("Gluten-Free Cupcakes","12 gluten-free vanilla cupcakes, freshly baked.",36,"gluten-free,vegetarian,cupcakes",0),
                ("Vanilla Cupcake","Classic vanilla cupcake with buttercream.",3.5,"vegetarian,cupcakes",0),
                ("Chocolate Cake","Rich chocolate cake, serves 8.",28,"vegetarian,cake,chocolate",0),
                ("Brownie Box","Box of 6 fudgy brownies.",18,"vegetarian,brownie",0),
                ("Custom Celebration Cake","Custom decorated cake; final quote confirmed by owner.",48,"custom,cake",0)]
            salon = [
                ("Hair Cut & Styling","Wash, haircut and professional styling.",25,"hair,styling",45),
                ("Facial","Refreshing facial treatment.",35,"skin,facial",40),
                ("Manicure & Pedicure","Nail care package.",42,"nails,beauty",60),
                ("Hair Color","Consultation and hair coloring service.",55,"hair,color",90)]
            for item in bakery:
                c.execute("INSERT INTO catalog(business_slug,name,description,price,tags,duration) VALUES(?,?,?,?,?,?)", ("sunrise-bakery",*item))
            for item in salon:
                c.execute("INSERT INTO catalog(business_slug,name,description,price,tags,duration) VALUES(?,?,?,?,?,?)", ("glam-style-salon",*item))

init_db()

def slugify(s):
    import re
    slug = re.sub(r"[^a-z0-9]+", "-", s.lower()).strip("-")
    return slug[:48] or "local-business"

def business(slug):
    with db() as c:
        row = c.execute("SELECT * FROM businesses WHERE slug=?", (slug,)).fetchone()
    return dict(row) if row else None

def catalog_for(slug):
    with db() as c:
        return [dict(r) for r in c.execute("SELECT * FROM catalog WHERE business_slug=? ORDER BY id", (slug,)).fetchall()]

def order_dict(row):
    return dict(row) if row else None

@app.route("/")
def home():
    return render_template("index.html", businesses=[business("sunrise-bakery"), business("glam-style-salon")],
                           orders=recent_orders(), gemini=bool(os.getenv("GEMINI_API_KEY")))

def recent_orders():
    with db() as c:
        return [dict(r) for r in c.execute("SELECT * FROM orders ORDER BY id DESC LIMIT 8").fetchall()]

@app.route("/onboard", methods=["POST"])
def onboard():
    name = request.form.get("name","").strip()
    if not name:
        flash("Please enter a business name.", "error")
        return redirect(url_for("home"))
    slug = slugify(name)
    category = request.form.get("category","Local business")
    description = request.form.get("description","A local business serving its community.")
    hours = request.form.get("hours","Mon-Sat 9:00 AM - 6:00 PM")
    capacity = max(1, min(100, int(request.form.get("capacity", 8) or 8)))
    policies = request.form.get("policies","Orders and bookings require confirmation.")
    with db() as c:
        try:
            c.execute("INSERT INTO businesses(slug,name,category,description,hours,capacity,policies) VALUES(?,?,?,?,?,?,?)",
                      (slug,name,category,description,hours,capacity,policies))
        except sqlite3.IntegrityError:
            slug = slug + "-" + secrets.token_hex(2)
            c.execute("INSERT INTO businesses(slug,name,category,description,hours,capacity,policies) VALUES(?,?,?,?,?,?,?)",
                      (slug,name,category,description,hours,capacity,policies))
        item_name = request.form.get("sample_item","Signature Service")
        price = max(0, float(request.form.get("sample_price", 15) or 15))
        c.execute("INSERT INTO catalog(business_slug,name,description,price,tags,duration) VALUES(?,?,?,?,?,?)",
                  (slug,item_name,"Starter catalog item. Edit or add more in your business setup.",price,"sample",30 if category.lower()=="salon" else 0))
    flash(f"Business created. MCP endpoint: /b/{slug}/mcp", "success")
    return redirect(url_for("home") + "#businesses")

@app.route("/api/businesses")
def api_businesses():
    with db() as c:
        rows = [dict(r) for r in c.execute("SELECT * FROM businesses ORDER BY id").fetchall()]
    return jsonify(rows)

@app.route("/api/catalog/<slug>")
def api_catalog(slug):
    b = business(slug)
    if not b: return jsonify({"error":"Business not found"}), 404
    return jsonify(catalog_for(slug))

@app.route("/api/orders")
def api_orders():
    return jsonify(recent_orders())

@app.route("/api/orders/<int:oid>/decision", methods=["POST"])
def decision(oid):
    action = request.json.get("action","reject")
    status = "approved" if action == "approve" else "rejected"
    with db() as c:
        c.execute("UPDATE orders SET status=?, owner_status=? WHERE id=? AND status IN ('pending_confirmation','pending_owner_approval')",
                  (status, status, oid))
    return jsonify({"ok":True,"status":status})

@app.route("/api/agent", methods=["POST"])
def agent():
    payload = request.get_json(force=True)
    prompt = (payload.get("message") or "").strip()
    slug = payload.get("business_slug") or "sunrise-bakery"
    b = business(slug)
    if not b: return jsonify({"error":"Business not found"}), 404
    result = run_agent(prompt, slug, b)
    return jsonify(result)

def run_agent(prompt, slug, b):
    """Deterministic agent workflow with optional Gemini-powered natural-language summary."""
    items = catalog_for(slug)
    low = prompt.lower()
    quantity = 12 if ("12" in low or "dozen" in low) else 1
    if "two" in low: quantity = 2
    if "six" in low: quantity = 6
    if "gluten" in low: matches = [x for x in items if "gluten-free" in x["tags"].lower() or "gluten-free" in x["name"].lower()]
    elif "cupcake" in low: matches = [x for x in items if "cupcake" in x["name"].lower()]
    elif "hair" in low or "salon" in low or "facial" in low: matches = [x for x in items if any(k in (x["name"]+" "+x["tags"]).lower() for k in ["hair","facial","skin"])]
    else: matches = items[:]
    budget = None
    import re
    m = re.search(r"(?:under|below|budget(?: of)?)\s*\$?\s*(\d+(?:\.\d+)?)", low)
    if m: budget = float(m.group(1))
    match = next((x for x in matches if budget is None or x["price"]*quantity <= budget), matches[0] if matches else None)
    if not match:
        return {"ok":False,"message":"I couldn't find a matching item in this business catalog. Try another item or business.","steps":[{"tool":"search_catalog","status":"completed","detail":"No matching catalog item"}]}
    total = round(match["price"]*quantity,2)
    slot = "Saturday, 4:00 PM" if "saturday" in low else ("Today, 4:00 PM" if "today" in low else "Next available slot")
    is_booking = b["category"].lower() == "salon"
    kind = "booking" if is_booking else "order"
    token = "oc_" + secrets.token_urlsafe(9)
    idem = hashlib.sha256((slug+"|"+prompt.lower()).encode()).hexdigest()
    with db() as c:
        existing = c.execute("SELECT * FROM orders WHERE idempotency_key=?", (idem,)).fetchone()
        if existing:
            order = dict(existing)
            return {"ok":True,"existing":True,"order":order,"message":f"I found an existing proposal for {order['item_name']}. Use its confirmation token to continue.","steps":[{"tool":"search_catalog","status":"completed","detail":f"Matched {order['item_name']}"},{"tool":"check_availability","status":"completed","detail":slot},{"tool":"propose_"+kind,"status":"completed","detail":"Idempotent retry: reused existing proposal"}]}
        c.execute("""INSERT INTO orders(token,idempotency_key,business_slug,kind,customer_request,item_name,quantity,slot,total,status,owner_status)
                     VALUES(?,?,?,?,?,?,?,?,?,'pending_confirmation',?)""",
                  (token,idem,slug,kind,prompt,match["name"],quantity,slot,total,"needs_approval" if total>100 else "not_required"))
        oid = c.execute("SELECT last_insert_rowid()").fetchone()[0]
        order = dict(c.execute("SELECT * FROM orders WHERE id=?", (oid,)).fetchone())
    steps = [
      {"tool":"get_business_info","status":"completed","detail":f"{b['name']} · {b['hours']}"},
      {"tool":"search_catalog","status":"completed","detail":f"Matched {quantity} × {match['name']}"},
      {"tool":"check_availability","status":"completed","detail":f"Slot checked: {slot}"},
      {"tool":"propose_booking" if is_booking else "propose_order","status":"completed","detail":f"Proposal total ${total:.2f}; token issued"}
    ]
    message = f"I found {quantity} × {match['name']} at {b['name']}. The estimated total is ${total:.2f}, for {slot}. Shall I confirm?"
    if os.getenv("GEMINI_API_KEY"):
        try:
            import requests
            model = os.getenv("GEMINI_MODEL","gemini-2.5-flash")
            url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={os.getenv('GEMINI_API_KEY')}"
            prompt_ai = f"Write a concise, friendly customer-facing response for this proposal. Do not change facts. Business={b['name']}; item={quantity} x {match['name']}; total=${total:.2f}; slot={slot}; policy={b['policies']}"
            rr = requests.post(url,json={"contents":[{"parts":[{"text":prompt_ai}]}]},timeout=12)
            if rr.ok:
                message = rr.json()["candidates"][0]["content"]["parts"][0]["text"]
        except Exception:
            pass
    return {"ok":True,"message":message,"order":order,"steps":steps,"requires_confirmation":True}

@app.route("/api/confirm", methods=["POST"])
def confirm():
    data = request.get_json(force=True)
    token = data.get("token","")
    yes = bool(data.get("confirm"))
    with db() as c:
        row = c.execute("SELECT * FROM orders WHERE token=?", (token,)).fetchone()
        if not row: return jsonify({"ok":False,"message":"Confirmation token not found."}), 404
        if not yes:
            c.execute("UPDATE orders SET status='cancelled' WHERE token=? AND status='pending_confirmation'", (token,))
            return jsonify({"ok":True,"message":"Proposal cancelled. No order or booking was committed."})
        if row["status"] in ("confirmed","approved","delivered"):
            return jsonify({"ok":True,"message":"Already confirmed. No duplicate order was created.","order":dict(row)})
        if row["total"] > 100:
            c.execute("UPDATE orders SET status='pending_owner_approval' WHERE token=?", (token,))
            return jsonify({"ok":True,"message":"Your request needs owner approval before it is finalized.","status":"pending_owner_approval"})
        c.execute("UPDATE orders SET status='confirmed' WHERE token=?", (token,))
        fresh = dict(c.execute("SELECT * FROM orders WHERE token=?", (token,)).fetchone())
    return jsonify({"ok":True,"message":"Confirmed! Your request is now committed.","order":fresh})

def mcp_tools():
    return [
      {"name":"get_business_info","description":"Get business profile, hours and policies.","inputSchema":{"type":"object","properties":{"business_slug":{"type":"string"}},"required":["business_slug"]}},
      {"name":"search_catalog","description":"Search catalog by keywords, dietary needs and budget.","inputSchema":{"type":"object","properties":{"business_slug":{"type":"string"},"query":{"type":"string"},"budget":{"type":"number"}},"required":["business_slug"]}},
      {"name":"check_availability","description":"Check availability for a proposed slot.","inputSchema":{"type":"object","properties":{"business_slug":{"type":"string"},"slot":{"type":"string"}},"required":["business_slug"]}},
      {"name":"propose_order","description":"Create an order proposal; does not commit it.","inputSchema":{"type":"object","properties":{"business_slug":{"type":"string"},"item_name":{"type":"string"},"quantity":{"type":"integer"},"slot":{"type":"string"},"customer_request":{"type":"string"}},"required":["business_slug","item_name"]}},
      {"name":"propose_booking","description":"Create a booking proposal; does not commit it.","inputSchema":{"type":"object","properties":{"business_slug":{"type":"string"},"item_name":{"type":"string"},"quantity":{"type":"integer"},"slot":{"type":"string"},"customer_request":{"type":"string"}},"required":["business_slug","item_name"]}},
      {"name":"confirm","description":"Commit or cancel a proposal after explicit customer confirmation.","inputSchema":{"type":"object","properties":{"token":{"type":"string"},"confirm":{"type":"boolean"}},"required":["token","confirm"]}},
      {"name":"get_status","description":"Get order or booking status.","inputSchema":{"type":"object","properties":{"token":{"type":"string"}},"required":["token"]}},
      {"name":"cancel","description":"Cancel an order or booking by confirmation token.","inputSchema":{"type":"object","properties":{"token":{"type":"string"}},"required":["token"]}}
    ]

def call_mcp_tool(name, args, slug_default):
    slug = args.get("business_slug") or slug_default
    b = business(slug)
    if name == "get_business_info":
        return b or {"error":"Business not found"}
    if name == "search_catalog":
        items = catalog_for(slug)
        q = args.get("query","").lower()
        budget = args.get("budget")
        found = [i for i in items if (not q or q in (i["name"]+" "+i["description"]+" "+i["tags"]).lower()) and (budget is None or i["price"] <= budget)]
        return {"results":found}
    if name == "check_availability":
        return {"available":bool(b),"slot":args.get("slot","Next available slot"),"capacity":b["capacity"] if b else 0}
    if name in ("propose_order","propose_booking"):
        item = args.get("item_name","")
        found = next((i for i in catalog_for(slug) if i["name"].lower()==item.lower()),None)
        if not found: return {"error":"Item not found in catalog"}
        qty = max(1,int(args.get("quantity",1)))
        token = "oc_" + secrets.token_urlsafe(9)
        idem = hashlib.sha256((slug+"|"+json.dumps(args,sort_keys=True)).encode()).hexdigest()
        with db() as c:
            old = c.execute("SELECT * FROM orders WHERE idempotency_key=?", (idem,)).fetchone()
            if old: return dict(old)
            c.execute("INSERT INTO orders(token,idempotency_key,business_slug,kind,customer_request,item_name,quantity,slot,total,status,owner_status) VALUES(?,?,?,?,?,?,?,?,?,'pending_confirmation','not_required')",
                      (token,idem,slug,name.replace("propose_",""),args.get("customer_request",""),item,qty,args.get("slot","Next available slot"),found["price"]*qty))
            return dict(c.execute("SELECT * FROM orders WHERE token=?", (token,)).fetchone())
    if name == "confirm":
        token = args.get("token","")
        with db() as c:
            row = c.execute("SELECT * FROM orders WHERE token=?", (token,)).fetchone()
            if not row: return {"error":"Token not found"}
            if args.get("confirm"):
                c.execute("UPDATE orders SET status='confirmed' WHERE token=? AND status='pending_confirmation'",(token,))
            else:
                c.execute("UPDATE orders SET status='cancelled' WHERE token=? AND status='pending_confirmation'",(token,))
            return dict(c.execute("SELECT * FROM orders WHERE token=?", (token,)).fetchone())
    if name == "get_status":
        with db() as c: row = c.execute("SELECT * FROM orders WHERE token=?", (args.get("token",""),)).fetchone()
        return dict(row) if row else {"error":"Token not found"}
    if name == "cancel":
        with db() as c:
            c.execute("UPDATE orders SET status='cancelled' WHERE token=? AND status NOT IN ('cancelled','rejected')",(args.get("token",""),))
            row = c.execute("SELECT * FROM orders WHERE token=?", (args.get("token",""),)).fetchone()
        return dict(row) if row else {"error":"Token not found"}
    return {"error":"Unknown tool"}

@app.route("/b/<slug>/mcp", methods=["POST","GET"])
def mcp_endpoint(slug):
    # Demo-compatible JSON-RPC MCP endpoint. For production Alexa+ onboarding, add OAuth 2.1 / PRM metadata.
    if request.method == "GET":
        return jsonify({"name":"Open Counter MCP endpoint","business_slug":slug,"transport":"Streamable HTTP","tools":len(mcp_tools())})
    payload = request.get_json(silent=True) or {}
    method = payload.get("method")
    rid = payload.get("id")
    if method == "initialize":
        result = {"protocolVersion":"2025-11-25","capabilities":{"tools":{"listChanged":False}},"serverInfo":{"name":"Open Counter","version":"1.0.0"}}
    elif method == "notifications/initialized":
        return "", 202
    elif method == "ping":
        result = {}
    elif method == "tools/list":
        result = {"tools":mcp_tools()}
    elif method == "tools/call":
        params = payload.get("params",{})
        name = params.get("name","")
        args = params.get("arguments",{})
        value = call_mcp_tool(name,args,slug)
        result = {"content":[{"type":"text","text":json.dumps(value,ensure_ascii=False)}],"isError":bool(isinstance(value,dict) and "error" in value)}
    elif method in ("resources/list","prompts/list"):
        result = {"resources":[]} if method=="resources/list" else {"prompts":[]}
    else:
        return jsonify({"jsonrpc":"2.0","id":rid,"error":{"code":-32601,"message":"Method not found"}}), 200
    return jsonify({"jsonrpc":"2.0","id":rid,"result":result})

@app.route("/health")
def health():
    return jsonify({"ok":True,"service":"Open Counter","database":"sqlite","ai":"gemini" if os.getenv("GEMINI_API_KEY") else "demo-agent"})

if __name__ == "__main__":
    app.run(host="127.0.0.1", port=int(os.getenv("PORT",5000)), debug=True)
