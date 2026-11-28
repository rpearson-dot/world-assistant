-- Same as CI: PostGIS's tiger geocoder is not used and slows the schema down; searches resolve in public.
DROP EXTENSION IF EXISTS postgis_tiger_geocoder CASCADE;
ALTER DATABASE wa_test SET search_path TO public;
