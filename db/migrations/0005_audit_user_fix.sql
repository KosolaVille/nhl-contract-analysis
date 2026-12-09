-- current_setting('app.user', true) returns '' (not NULL) once the setting has been used
-- in the session, so the audit log could record an empty user. Fall back to current_user.
CREATE OR REPLACE FUNCTION contracts.log_contract_change() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
    INSERT INTO contracts.audit_log (table_name, record_id, action, changed_by, old_row, new_row)
    VALUES (
        TG_TABLE_NAME,
        COALESCE(NEW.contract_id, OLD.contract_id),
        TG_OP,
        COALESCE(NULLIF(current_setting('app.user', true), ''), current_user),
        CASE WHEN TG_OP IN ('UPDATE', 'DELETE') THEN to_jsonb(OLD) END,
        CASE WHEN TG_OP IN ('INSERT', 'UPDATE') THEN to_jsonb(NEW) END
    );
    RETURN COALESCE(NEW, OLD);
END;
$$;
