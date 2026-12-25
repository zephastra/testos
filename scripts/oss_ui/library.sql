CREATE TABLE shelves(id integer PRIMARY KEY, name varchar(64) NOT NULL);
CREATE TABLE books(id integer PRIMARY KEY, note varchar(64) NOT NULL,
 genre varchar(64) NOT NULL, caption varchar(64) NOT NULL,
 shelf_id integer NOT NULL REFERENCES shelves(id));
INSERT INTO shelves VALUES (3,'Blue'),(4,'Orange');
INSERT INTO books VALUES
(7,'Keep me','History','Ancient Cities',3),(8,'On loan','Novel','Spring',4);
INSERT INTO directus_collections(collection, accountability)
VALUES ('books','all'),('shelves','all');
INSERT INTO directus_fields(collection,field,interface,special,hidden,readonly)
VALUES ('books','id','input',null,true,true),
('books','shelf_id','select-dropdown-m2o','m2o',true,true);
