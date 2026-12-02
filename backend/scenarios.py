from dataclasses import dataclass
from textwrap import dedent


def clean(text: str) -> str:
    return dedent(text).lstrip()


@dataclass(frozen=True)
class Scenario:
    id: str
    title: str
    subtitle: str
    language: str
    filename: str
    severity: str
    tags: tuple[str, ...]
    code: str
    tests: str
    logs: str


SCENARIOS = {
    "sql-auth": Scenario(
        "sql-auth",
        "Authentication bypass",
        "SQL injection in a FastAPI login route",
        "python",
        "app.py",
        "critical",
        ("CWE-89", "SQL injection", "FastAPI"),
        clean("""
            import sqlite3
            from fastapi import FastAPI

            app = FastAPI()

            @app.get("/login")
            def login(username: str, password: str):
                with sqlite3.connect(":memory:") as db:
                    db.execute("CREATE TABLE users (username TEXT, password TEXT)")
                    db.execute("INSERT INTO users VALUES (?, ?)", ("admin", "correct-password"))
                    query = f"SELECT username FROM users WHERE username = '{username}' AND password = '{password}'"
                    user = db.execute(query).fetchone()
                return {"authenticated": user is not None}
        """),
        clean("""
            from fastapi.testclient import TestClient
            from app import app

            client = TestClient(app)

            def test_valid_credentials():
                assert client.get("/login", params={"username": "admin", "password": "correct-password"}).json()["authenticated"]

            def test_wrong_password():
                assert not client.get("/login", params={"username": "admin", "password": "wrong"}).json()["authenticated"]

            def test_sql_injection_rejected():
                payload = "admin' --"
                assert not client.get("/login", params={"username": payload, "password": "wrong"}).json()["authenticated"]

            def test_quote_handled_without_server_error():
                response = client.get("/login", params={"username": "O'Reilly", "password": "x"})
                assert response.status_code == 200
                assert not response.json()["authenticated"]
        """),
        "FAILED test_sql_injection_rejected: AssertionError: authentication bypass; CWE-89 in app.py",
    ),
    "async-race": Scenario(
        "async-race",
        "Reservation race condition",
        "Concurrent workers oversell the final slot",
        "python",
        "app.py",
        "high",
        ("asyncio", "Race condition", "Boundary bug"),
        clean("""
            import asyncio

            async def reserve_many(requests: int, capacity: int):
                reserved = 0
                async def reserve():
                    nonlocal reserved
                    if reserved <= capacity:
                        previous = reserved
                        await asyncio.sleep(0)
                        reserved = previous + 1
                        return True
                    return False
                results = await asyncio.gather(*(reserve() for _ in range(requests)))
                return {"reserved": reserved, "accepted": sum(results)}
        """),
        clean("""
            import asyncio
            from app import reserve_many

            def test_concurrent_reservations_are_atomic():
                result = asyncio.run(reserve_many(8, 10))
                assert result == {"reserved": 8, "accepted": 8}

            def test_capacity_boundary():
                result = asyncio.run(reserve_many(8, 3))
                assert result == {"reserved": 3, "accepted": 3}

            def test_zero_capacity():
                assert asyncio.run(reserve_many(2, 0)) == {"reserved": 0, "accepted": 0}

            def test_empty_batch():
                assert asyncio.run(reserve_many(0, 3)) == {"reserved": 0, "accepted": 0}
        """),
        "FAILED test_concurrent_reservations_are_atomic: AssertionError: reserved=1, accepted=8; test_capacity_boundary failed",
    ),
    "secret-validation": Scenario(
        "secret-validation",
        "Leaked secret & unsafe input",
        "A JavaScript checkout accepts invalid quantities",
        "javascript",
        "app.js",
        "critical",
        ("CWE-798", "JavaScript", "Validation"),
        clean("""
            const API_KEY = "sk-demo-exposed-not-a-real-key";

            function checkout(quantity, unitPrice) {
              return { total: quantity * unitPrice, apiKey: API_KEY };
            }

            module.exports = { checkout };
        """),
        clean("""
            import json
            import subprocess

            def checkout(quantity, price):
                script = "const {checkout}=require('./app.js'); try { console.log(JSON.stringify(checkout(" + json.dumps(quantity) + "," + json.dumps(price) + "))); } catch(e) { console.log(JSON.stringify({error:e.message})); }"
                result = subprocess.run(["node", "--max-old-space-size=64", "-e", script], capture_output=True, text=True, timeout=3, check=True)
                return json.loads(result.stdout)

            def test_valid_checkout():
                assert checkout(2, 12.5)["total"] == 25

            def test_secret_never_returned():
                assert "apiKey" not in checkout(1, 10)

            def test_negative_quantity():
                assert "error" in checkout(-1, 10)

            def test_fractional_quantity():
                assert "error" in checkout(1.5, 10)

            def test_string_quantity():
                assert "error" in checkout("2", 10)

            def test_negative_price():
                assert "error" in checkout(1, -10)

            def test_zero_quantity():
                assert "error" in checkout(0, 10)
        """),
        "FAILED test_secret_never_returned: apiKey leaked; FAILED test_negative_quantity: total=-10",
    ),
}


def public_scenarios() -> list[dict]:
    return [
        dict(
            id=s.id,
            title=s.title,
            subtitle=s.subtitle,
            language=s.language,
            filename=s.filename,
            severity=s.severity,
            tags=s.tags,
            code=s.code,
            tests=s.tests,
            logs=s.logs,
        )
        for s in SCENARIOS.values()
    ]
