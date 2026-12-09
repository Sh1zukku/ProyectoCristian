-- Se ejecuta solo la primera vez que se crea el volumen, como POSTGRES_USER
-- (que queda como dueño de la base).
-- La base de desarrollo la crea la imagen a partir de POSTGRES_DB.
CREATE DATABASE docvet_test;
