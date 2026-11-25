"""Database-level protection for the stock ledger, audit log and invoices

Revision ID: 0002
Revises: 0001
"""
from alembic import op

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        CREATE FUNCTION forbid_change() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
            RAISE EXCEPTION '% on % is not permitted: records are immutable', TG_OP, TG_TABLE_NAME;
        END $$
    """)
    for table in ("stock_movements", "audit_logs"):
        op.execute(f"CREATE TRIGGER {table}_append_only BEFORE UPDATE OR DELETE ON {table} "
                   "FOR EACH ROW EXECUTE FUNCTION forbid_change()")
    for table in ("invoices", "invoice_items", "credit_notes"):
        op.execute(f"CREATE TRIGGER {table}_no_delete BEFORE DELETE ON {table} "
                   "FOR EACH ROW EXECUTE FUNCTION forbid_change()")
    # A posted invoice's financial content can never be rewritten; only cancellation fields change.
    op.execute("""
        CREATE FUNCTION protect_invoice() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
            IF (to_jsonb(NEW) - ARRAY['status','cancelled_at','cancel_reason','updated_at','updated_by'])
               IS DISTINCT FROM
               (to_jsonb(OLD) - ARRAY['status','cancelled_at','cancel_reason','updated_at','updated_by'])
               OR OLD.status = 'CANCELLED' THEN
                RAISE EXCEPTION 'posted invoice % cannot be modified', OLD.invoice_number;
            END IF;
            RETURN NEW;
        END $$
    """)
    op.execute("CREATE TRIGGER invoices_protect BEFORE UPDATE ON invoices "
               "FOR EACH ROW EXECUTE FUNCTION protect_invoice()")
    op.execute("CREATE TRIGGER invoice_items_no_update BEFORE UPDATE ON invoice_items "
               "FOR EACH ROW EXECUTE FUNCTION forbid_change()")


def downgrade() -> None:
    op.execute("DROP TRIGGER invoice_items_no_update ON invoice_items")
    op.execute("DROP TRIGGER invoices_protect ON invoices")
    for table in ("invoices", "invoice_items", "credit_notes"):
        op.execute(f"DROP TRIGGER {table}_no_delete ON {table}")
    for table in ("stock_movements", "audit_logs"):
        op.execute(f"DROP TRIGGER {table}_append_only ON {table}")
    op.execute("DROP FUNCTION protect_invoice()")
    op.execute("DROP FUNCTION forbid_change()")
