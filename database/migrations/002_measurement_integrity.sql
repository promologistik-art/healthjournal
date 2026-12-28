CREATE OR REPLACE FUNCTION enforce_measurement_detail_pair()
RETURNS TRIGGER
LANGUAGE plpgsql
AS $$
DECLARE
    target_id UUID;
    target_kind TEXT;
    pressure_count INTEGER;
    glucose_count INTEGER;
BEGIN
    IF TG_TABLE_NAME = 'measurements' THEN
        target_id := COALESCE(NEW.id, OLD.id);
    ELSE
        target_id := COALESCE(NEW.measurement_id, OLD.measurement_id);
    END IF;

    SELECT kind INTO target_kind FROM measurements WHERE id = target_id;
    IF NOT FOUND THEN
        RETURN NULL;
    END IF;

    SELECT count(*) INTO pressure_count FROM pressure_details WHERE measurement_id = target_id;
    SELECT count(*) INTO glucose_count FROM glucose_details WHERE measurement_id = target_id;

    IF target_kind = 'pressure' AND (pressure_count <> 1 OR glucose_count <> 0) THEN
        RAISE EXCEPTION 'Measurement % must have exactly one pressure detail row', target_id;
    ELSIF target_kind = 'glucose' AND (glucose_count <> 1 OR pressure_count <> 0) THEN
        RAISE EXCEPTION 'Measurement % must have exactly one glucose detail row', target_id;
    END IF;

    RETURN NULL;
END;
$$;

CREATE CONSTRAINT TRIGGER measurements_detail_integrity
AFTER INSERT OR UPDATE ON measurements
DEFERRABLE INITIALLY DEFERRED
FOR EACH ROW EXECUTE FUNCTION enforce_measurement_detail_pair();

CREATE CONSTRAINT TRIGGER pressure_detail_integrity
AFTER INSERT OR UPDATE OR DELETE ON pressure_details
DEFERRABLE INITIALLY DEFERRED
FOR EACH ROW EXECUTE FUNCTION enforce_measurement_detail_pair();

CREATE CONSTRAINT TRIGGER glucose_detail_integrity
AFTER INSERT OR UPDATE OR DELETE ON glucose_details
DEFERRABLE INITIALLY DEFERRED
FOR EACH ROW EXECUTE FUNCTION enforce_measurement_detail_pair();
