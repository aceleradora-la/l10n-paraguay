This module needs the `sifen` and `signxml` Python libraries. Install them
with the versions listed in the repository:

```
pip install -r requirements.txt
```

Do not install `signxml` 4 or later: it requires `cryptography` 43 or later,
which Odoo 19 does not support.
