# DuckDB SQL export

Unsheet can translate supported transformations into a read-only DuckDB query. The query accepts tables you load, with names matching the workflow's input roles. You can inspect it, run it independently, or use the final `SELECT` in another query. Unsheet does not execute exported SQL on the server.

## Run the sales demo

Save the exported query as `sales.sql` next to the application checkout. Start DuckDB from the checkout so the input path resolves.

```sql
SET preserve_insertion_order = true;
CREATE TABLE sales AS
SELECT * FROM read_csv(
    'examples/datasets/sales-sales.csv',
    types = {'transaction_id': 'VARCHAR', 'quantity': 'BIGINT',
             'unit_price': 'DOUBLE', 'discount': 'DOUBLE',
             'region': 'VARCHAR', 'status': 'VARCHAR'}
);
.read sales.sql
```

Use the same input order as the spreadsheet when row order matters. The query carries an internal row number to retain first occurrences during deduplication and stable ties during sorting. Join results keep left input order and right match order. Original names and types matter. Keep identifiers, leading zeros, and date strings as `VARCHAR` when Unsheet treats them as text, and use compatible column types for comparisons and joins. Import blanks as SQL `NULL` when they represent missing cells.

For a query generated directly from a definition, Unsheet exports only when it can establish the output schema and resolve every needed column. An export from a run uses its captured input columns and can preserve pass-through columns. A stored column mapping is applied at the query input, so source tables must retain their original column names.

## Supported operations

- Select, drop, rename, and reorder columns.
- Filter, sort, deduplicate using the first row, and drop rows containing missing values.
- Fill missing values, replace values with a compatible type, trim text, and change ASCII text case.
- Add conditional columns with compatible branch types. Calculate columns using addition, subtraction, multiplication, and division with a null result for a zero divisor.
- Group and aggregate, join, concatenate, and mark results for export.

Use Python export for date parsing, type conversions, pivoting, unpivoting, validation steps, modulo, Unicode case conversion, and workflows with mixed-type spreadsheet columns. DuckDB and Python can accumulate floating-point sums differently. Use a numeric tolerance when comparing those results. DuckDB uses fixed-width numeric types, so extreme integer values can exceed the database's limits. The query yields transformed rows. Per-step diagnostics and validation reports are available from an Unsheet run.

## Test against DuckDB

The compiler has no third-party runtime dependency. Python 3.13 and DuckDB 2.0.1 were used for query parity testing.

```sh
python3.13 -m venv /tmp/unsheet-sql-test
/tmp/unsheet-sql-test/bin/python -m pip install duckdb==2.0.1
/tmp/unsheet-sql-test/bin/python -m unittest discover -s tests -p test_sql.py -v
```

The optional DuckDB tests compare all four synthetic demos with the Python engine and their independent expected outputs. [DuckDB order guarantees](https://duckdb.org/docs/current/sql/dialect/order_preservation)
