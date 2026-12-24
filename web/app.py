"""The web pages. Each function handles one address (route) of the website."""
import os
import secrets
from datetime import datetime, timedelta
from functools import wraps
from pathlib import Path

from flask import Flask, abort, flash, g, redirect, render_template, request, session, url_for
from werkzeug.security import check_password_hash, generate_password_hash

from blockchain.crypto import WrongPassword
from blockchain.network import Network, NetworkError
from blockchain.smart_contract import ContractError
from ml.contracts import CATEGORY_NAMES
from ml.engine import WEIGHTS, Engine

from .service import Service
from .store import Store

DATA_FOLDER = Path(__file__).resolve().parent.parent / "data"


class FormError(Exception):
    """The user typed something that cannot be used."""


def secret_key(folder):
    """Create a random key once and keep it, so logins survive a restart."""
    path = Path(folder) / "secret.key"
    if not path.exists():
        path.write_text(secrets.token_hex(32), encoding="utf-8")
    return path.read_text(encoding="utf-8")


def text(name, label, longest=5000):
    value = request.form.get(name, "").strip()
    if not value:
        raise FormError(f"{label} is required.")
    if len(value) > longest:
        raise FormError(f"{label} is too long.")
    return value


def number(name, label, smallest=0, largest=10**12):
    try:
        value = int(request.form.get(name, ""))
    except ValueError:
        raise FormError(f"{label} must be a whole number.") from None
    if not smallest <= value <= largest:
        raise FormError(f"{label} must be between {smallest:,} and {largest:,}.")
    return value


def create_app(folder=DATA_FOLDER, clock=None):
    app = Flask(__name__)
    service = Service(Network(folder, clock), Store(Path(folder) / "private.db"), Engine())
    app.config.update(SECRET_KEY=secret_key(folder), SESSION_COOKIE_SAMESITE="Lax",
                      MAX_CONTENT_LENGTH=1_000_000)
    app.service = service
    network = service.network

    # ---------- login and safety ----------

    @app.before_request
    def prepare():
        g.user = None
        if request.endpoint == "static":
            return
        if "username" in session:
            try:
                g.user = network.contract.users.get(session["username"])
            except NetworkError:
                # Keep the integrity page usable, because that is where the damage is repaired.
                g.user = {"username": session["username"], "role": session.get("role"), "organisation": ""}
        session.setdefault("token", secrets.token_hex(16))
        # Stops other websites from submitting our forms (CSRF).
        if request.method == "POST" and not secrets.compare_digest(
                request.form.get("token", ""), session["token"]):
            abort(400)

    @app.context_processor
    def shared():
        def company(username):
            try:
                return network.contract.users[username]["organisation"]
            except (KeyError, NetworkError):
                return username
        return {"user": g.get("user"), "token": session.get("token", ""), "company": company}

    app.jinja_env.filters["money"] = lambda value: f"₹{value:,.0f}"
    app.jinja_env.filters["when"] = lambda value: datetime.fromisoformat(value).strftime("%d %b %Y, %H:%M")
    app.jinja_env.filters["percent"] = lambda value: f"{value:.0%}"

    def needs(*roles):
        def decorator(page):
            @wraps(page)
            def wrapper(*args, **kwargs):
                if g.user is None:
                    return redirect(url_for("login"))
                if roles and g.user["role"] not in roles:
                    abort(403)
                return page(*args, **kwargs)
            return wrapper
        return decorator

    def attempt(action, success):
        """Run an action and show either the success message or the exact rule that was broken."""
        try:
            action()
            flash(success, "good")
            return True
        except (FormError, ContractError, NetworkError, WrongPassword) as error:
            flash(str(error), "bad")
            return False

    @app.errorhandler(NetworkError)
    def network_down(error):
        flash(str(error), "bad")
        return redirect(url_for("nodes") if g.get("user") else url_for("login"))

    @app.route("/login", methods=["GET", "POST"])
    def login():
        if request.method == "POST":
            account = service.store.account(request.form.get("username", "").strip().lower())
            if account and check_password_hash(account["password_hash"], request.form.get("password", "")):
                session.clear()
                session["username"] = account["username"]
                session["role"] = network.contract.users[account["username"]]["role"]
                return redirect(url_for("dashboard"))
            flash("Wrong username or password.", "bad")
        return render_template("login.html")

    @app.post("/logout")
    def logout():
        session.clear()
        return redirect(url_for("login"))

    @app.route("/register", methods=["GET", "POST"])
    def register():
        def action():
            username = text("username", "Username", 30).lower()
            if not username.isalnum():
                raise FormError("The username can only contain letters and numbers.")
            if service.store.account(username):
                raise FormError("This username is already taken.")
            password = request.form.get("password", "")
            if len(password) < 6:
                raise FormError("The password needs at least 6 characters.")
            past = number("past_contracts", "Past contracts", 0, 10000)
            profile = {"registration_no": text("registration_no", "Registration number", 50),
                       "past_contracts": past,
                       "past_overruns": number("past_overruns", "Contracts over budget", 0, past)}
            service.register_bidder(username, password, generate_password_hash(password),
                                    text("organisation", "Company name", 100), profile)
        if request.method == "POST" and attempt(action, "Registered. An auditor must verify you before you can bid."):
            return redirect(url_for("login"))
        return render_template("register.html")

    # ---------- tenders ----------

    @app.get("/")
    @needs()
    def dashboard():
        contract, now = network.contract, network.clock()
        tenders = [{**t, "stage": contract.stage(t, now)} for t in reversed(contract.tenders.values())]
        stats = {"Tenders": len(tenders), "Taking bids": sum(t["stage"] == "bidding" for t in tenders),
                 "Bids received": sum(len(t["bids"]) for t in tenders), "Blocks": len(network.blocks)}
        return render_template("dashboard.html", tenders=tenders, stats=stats)

    @app.route("/tenders/new", methods=["GET", "POST"])
    @needs("officer")
    def new_tender():
        tender_id = "TND-" + secrets.token_hex(3).upper()

        def action():
            requirements = [line.strip() for line in text("requirements", "Requirements").splitlines() if line.strip()]
            milestones = []
            for line in text("milestones", "Milestones").splitlines():
                if not line.strip():
                    continue
                title, _, share = line.rpartition(",")
                if not title.strip() or not share.strip().isdigit():
                    raise FormError("Write each milestone as: name, percent")
                milestones.append({"title": title.strip(), "percent": int(share)})
            category = request.form.get("category")
            if category not in CATEGORY_NAMES:
                raise FormError("Choose a category.")
            deadline = datetime.fromisoformat(network.clock()) + timedelta(
                minutes=number("bidding_minutes", "Bidding time", 1, 525600))
            opening = deadline + timedelta(minutes=number("opening_minutes", "Opening time", 1, 525600))
            service.send("CREATE_TENDER", g.user["username"], request.form.get("password", ""),
                         tender_id=tender_id, title=text("title", "Title", 150), category=category,
                         description=text("description", "Description"), requirements=requirements,
                         estimated_value=number("estimated_value", "Estimated value", 1),
                         expected_days=number("expected_days", "Expected days", 1, 10000),
                         milestones=milestones, deadline=deadline.isoformat(timespec="seconds"),
                         opening_deadline=opening.isoformat(timespec="seconds"))
        if request.method == "POST" and attempt(action, "The tender is published on the blockchain."):
            return redirect(url_for("tender", tender_id=tender_id))
        return render_template("new_tender.html", categories=CATEGORY_NAMES)

    @app.get("/tenders/<tender_id>")
    @needs()
    def tender(tender_id):
        contract = network.contract
        item = contract.tenders.get(tender_id) or abort(404)
        stage = contract.stage(item, network.clock())
        results, problems, genuine = [], [], True
        if item["award"]:
            results, genuine = service.saved_report(item)
        elif stage == "evaluation":
            results, problems = service.evaluate(item)
        mine = next((b for b in item["bids"].values() if b["bidder"] == g.user["username"]), None)
        return render_template("tender.html", tender=item, stage=stage, results=results, problems=problems,
                               genuine=genuine, mine=mine, weights=WEIGHTS)

    @app.post("/tenders/<tender_id>/<action>")
    @needs("officer", "bidder")
    def tender_action(tender_id, action):
        item = network.contract.tenders.get(tender_id) or abort(404)
        username, password = g.user["username"], request.form.get("password", "")

        def send(kind, **data):
            service.send(kind, username, password, tender_id=tender_id, **data)

        actions = {
            "bid": (lambda: service.submit_bid(username, password, tender_id,
                                               number("amount", "Price", 1), number("days", "Days", 1, 10000),
                                               text("proposal", "Proposal", 20000)),
                    "Your bid is sealed. Only its hash is public. Open it after the deadline."),
            "open": (lambda: service.open_bid(username, password, tender_id, text("bid_id", "Bid")),
                     "Your bid is open and matches its sealed hash."),
            "award": (lambda: service.award(username, password, item, text("bid_id", "Bid"),
                                            request.form.get("reason", "").strip()),
                      "The contract is awarded and recorded on the blockchain."),
            "cancel": (lambda: send("CANCEL_TENDER", reason=text("reason", "Reason")), "The tender is cancelled."),
            "submit-milestone": (lambda: send("SUBMIT_MILESTONE", milestone=number("milestone", "Milestone"),
                                              evidence=text("evidence", "Evidence")), "The milestone is submitted."),
            "approve-milestone": (lambda: send("APPROVE_MILESTONE", milestone=number("milestone", "Milestone")),
                                  "The milestone is approved and its payment is recorded."),
        }
        if action not in actions:
            abort(404)
        attempt(*actions[action])
        return redirect(url_for("tender", tender_id=tender_id))

    # ---------- audit ----------

    @app.route("/bidders", methods=["GET", "POST"])
    @needs("auditor", "officer")
    def bidders():
        if request.method == "POST":
            if g.user["role"] != "auditor":
                abort(403)
            name = request.form.get("username", "")
            if not service.store.account(name):
                abort(404)
            attempt(lambda: service.verify_bidder(g.user["username"], request.form.get("password", ""), name),
                    "The bidder is verified.")
            return redirect(url_for("bidders"))
        rows = [{**u, "profile": service.store.account(u["username"])["profile"]}
                for u in network.contract.users.values() if u["role"] == "bidder"]
        return render_template("bidders.html", bidders=sorted(rows, key=lambda b: b["verified"]))

    @app.get("/collusion")
    @needs("auditor", "officer")
    def collusion():
        pairs, groups, minimum = service.collusion()
        return render_template("collusion.html", pairs=pairs, groups=groups, minimum=minimum)

    @app.get("/blockchain")
    @needs()
    def explorer():
        return render_template("explorer.html", blocks=list(reversed(network.blocks)))

    @app.route("/integrity", methods=["GET", "POST"])
    @needs()
    def nodes():
        if request.method == "POST":
            if g.user["role"] != "auditor":
                abort(403)
            node, action = request.form.get("node", ""), request.form.get("action", "")
            if action == "repair":
                attempt(lambda: network.repair(node), "The copy was restored from the majority.")
            elif action in ("edit", "remine", "delete"):
                attempt(lambda: flash(network.attack(node, action), "bad"), "The attack is finished. See what the check found.")
            else:
                abort(404)
            return redirect(url_for("nodes"))
        return render_template("nodes.html", nodes=network.audit(), agreed=network.majority_node is not None)

    @app.get("/models")
    @needs()
    def models():
        return render_template("models.html", reports=service.engine.reports)

    return app
