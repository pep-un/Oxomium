# Python dependency locks

These locks target CPython 3.11–3.14. Docker installs the runtime lock only. Add the CI lock for lint and coverage. Both require wheels and verified hashes. The universal locks include platform markers and transitive dependencies (27,808 bytes combined initially). Use uv 0.13.9 and repeat the compile commands in their headers after editing requirements.txt or requirements-ci.in. For security updates append --upgrade-package NAME to the relevant command. Review version and hash changes, run the four Python jobs and rebuild Alpine before accepting updates. Install locally with:

```sh
python -m pip install --only-binary=:all: --require-hashes -r requirements.lock -r requirements-ci.lock
python -m pip check
```
