# Contributing

Write in Spanish, Portuguese or English.

- **Found input that breaks something?** Open an issue with a few invented rows that keep the original shape. Never post real names, plates, tax numbers or documents.
- **Changing behavior?** Open an issue first. A pull request needs a test that fails without the change.
- **Adding a rule check?** Add a case that passes, one that is held and one that is refused, and show in a test that breaking the rule makes the suite fail.
- **Security problem?** Use "Report a vulnerability" in the Security tab, not a public issue.

```sh
pip install -r requirements.txt
python -m unittest discover -s tests
python run_workbench.py eval
```
