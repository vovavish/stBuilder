-- Optional source extension for the disposable DocDokuPLM 2.6.2 stand only.
-- Run through the stand's PostgreSQL container. No production schema is targeted.
\set ON_ERROR_STOP on
BEGIN;
DO $$
BEGIN
  IF current_database() <> 'docdokuplm' OR current_user <> 'plm_r1' THEN
    RAISE EXCEPTION 'Wrong stand';
  END IF;
END $$;
CREATE FUNCTION public.stbuilder_r1_release() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
  PERFORM pg_notify('stbuilder_r1_release', json_build_object(
    'kind','part.released','workspace',NEW.workspace_id,
    'part',NEW.partmaster_partnumber,'revision',NEW.version,
    'releaseDate',NEW.release_date)::text);
  RETURN NEW;
END $$;
CREATE TRIGGER stbuilder_r1_after_release
AFTER UPDATE OF release_date ON public.partrevision
FOR EACH ROW WHEN (OLD.release_date IS NULL AND NEW.release_date IS NOT NULL)
EXECUTE FUNCTION public.stbuilder_r1_release();
COMMIT;
LISTEN stbuilder_r1_release;
\echo LISTENER_READY
SELECT pg_sleep(50);
UNLISTEN stbuilder_r1_release;
BEGIN;
DROP TRIGGER stbuilder_r1_after_release ON public.partrevision;
DROP FUNCTION public.stbuilder_r1_release();
COMMIT;
\echo EXTENSION_REMOVED
