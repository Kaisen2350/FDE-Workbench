# Example import files

Every place, organization, receipt and quantity here is invented. The files match a new database made by `seed-demo`. `tests/test_examples.py` imports each one and checks the result below.

An import applies completely or not at all. Each file with mistakes also contains a correct row, to show that nothing is imported while one row is wrong. Row numbers are the ones a spreadsheet shows, so the first row of data is row 2.

| File | Result |
|---|---|
| `lots-valid.csv` | Imports 5 lots |
| `requests-valid.csv` | Imports 4 requests. It uses semicolons and a decimal comma, as spreadsheets set to Spanish often do |
| `lots-ambiguous-thousands.csv` | Rows 3 and 4 refused: `1.500` and `1,500` could mean one and a half or fifteen hundred |
| `lots-wrong-date.csv` | Rows 3 and 4 refused: 31 February, and a date with the month first |
| `lots-undefined-pack.csv` | Row 3 refused: nobody has defined how many blankets a `bolsa` holds |
| `lots-repeated-receipt.csv` | Rows 2 and 4 refused: `REM-001` is already in the demo stock, and `FICTICIO-501` appears twice |
| `requests-unknown-unit-kit.csv` | Row 3 refused: `kit` is not a unit. The item "Kit de higiene" is counted in `unidad` |

Lots are imported by a warehouse user (`demo-deposito`). Requests are imported by an intake user or a coordinator (`demo-carga`, `demo-coordina`).

To import without the web interface, start the demo server and run this from the application folder, with the password that `seed-demo` printed:

```sh
curl -c /tmp/flood-cookie -H 'x-flood-client: 1' -H 'content-type: application/json' \
  -d '{"username": "demo-deposito", "password": "PASSWORD"}' http://127.0.0.1:8080/api/login
curl -b /tmp/flood-cookie -H 'x-flood-client: 1' --data-binary @examples/lots-valid.csv \
  'http://127.0.0.1:8080/api/import/lots?commit=true'
```

Without `?commit=true` the server checks the file and changes nothing. The same file cannot be imported twice.
