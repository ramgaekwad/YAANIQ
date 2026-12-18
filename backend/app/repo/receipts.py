"""Optional replay protection for successful Phase 1 booking commands."""

from uuid import UUID
from fastapi import HTTPException


class Receipt:
    def __init__(self, db, uid, operation, key, payload):
        self.db = db
        self.payload = payload
        self.result = None
        self.identity = None
        if key is None:
            return
        try:
            self.identity = (uid, operation, str(UUID(key)))
        except ValueError:
            raise HTTPException(422, "Invalid Idempotency-Key.") from None
        row = db.execute(
            """SELECT * FROM operation_receipts
        WHERE user_id=? AND operation=? AND request_key=?""",
            self.identity,
        ).fetchone()
        if row:
            if row["fingerprint"] != payload:
                raise HTTPException(409, "Idempotency key already used.")
            self.result = {"status": row["result_status"]}
            if operation == "reserve":
                self.result["id"] = row["booking_id"]

    def save(self, booking, status):
        if self.identity:
            self.db.execute(
                """INSERT INTO operation_receipts
            (user_id,operation,request_key,fingerprint,booking_id,result_status)
            VALUES(?,?,?,?,?,?)""",
                (*self.identity, self.payload, booking, status),
            )
