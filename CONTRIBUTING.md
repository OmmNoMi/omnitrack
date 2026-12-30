# Contributing to OmniTrack

We welcome contributions to **OmniTrack**!

## Development Workflow
1. Fork and clone the repository.
2. Link to your local Frappe bench:
   ```bash
   bench get-app https://github.com/OmmNoMi/omnitrack
   bench --site <your-site> install-app omnitrack
   ```
3. Run tests before submitting a Pull Request:
   ```bash
   bench --site <your-site> run-tests --app omnitrack
   ```

## Opening a pull request
A reviewer should be able to decide from the page alone, without installing the branch.
1. Take the "before" pictures first, then make the change, then the same pictures again. Use made-up data: this repository is public.
2. Write the description in a file from `.github/PULL_REQUEST_TEMPLATE.md` and check it: `python3 scripts/check_pr.py body.md`
3. Run what GitHub runs: `npm run build`, `npm run test:static`, `test:bundle`, `test:smoke`, `test:interactions`, `test:invariants`, `test:axe` and `test:js`.
4. Run what it does not: the server tests above, `npm run test:fixtures` and `npm run test:mutation`. These need a bench, so paste the result under "Checks".

Never describe a security hole in an issue or pull request. See `SECURITY.md`.

## Code Style
- Use `ruff` for Python linting and formatting.
- Follow Frappe Framework standards and naming conventions.
- Maintain WCAG 2.2 AA accessibility standards across UI components.
