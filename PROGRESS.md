# PROGRESS.md

If context is lost: re-read this file, then SPEC.md section 15, then continue with "Next".

## Phase 0: versions, scaffolding and the SEC probe (done)
**Done**
- Toolchain installed by `scripts/install_toolchain.sh` (sha256-verified downloads). Installed versions (from the tools themselves):
  - `java -version`: openjdk version "21.0.13" 2026-10-20 LTS (Temurin-21.0.13+9)
  - `node --version`: v24.22.1; `npm --version`: 11.19.1
  - `uv --version`: uv 0.13.6; Python 3.12.16 (uv-managed)
  - `terraform version`: Terraform v1.17.1
  - `tflint --version`: TFLint version 0.65.0
  - `trivy --version`: Version: 0.76.1
  - `docker --version`: Docker version 29.9.3; Compose v5.7.1 (preinstalled)
  - `psql --version`: 16.15 (Ubuntu client; the server image is 18.6)
  - Cypress system libraries (libgtk-3, libgbm, libnss3, libasound2t64, xvfb, …) installed with apt.
- VERSIONS.md: every pin with its release date and source; base images pinned by digest.
- Repo layout from SPEC section 4 scaffolded; Makefile with `help`; `.env.example`; `.gitignore`.
- SEC probe: `scripts/probe.py` → `docs/probe_evidence.md` (generated) → PROBE.md (answers to all 8 questions).
- Spec changes from the probe: DECISIONS D-003 (direct Q4 exists in older 10-Ks), D-004 (`Revenues` first in revenue
  priority), D-005 (formerNames normalization), D-006 (cash flow not always YTD-only). SPEC.md updated.

**Check output**
- `make probe` → `wrote docs/probe_evidence.md; requests=69 max_in_1s=8`
- PROBE.md answers Q1–Q8 with URLs and JSON excerpts; 10-K/A company: TSN.

**Interview notes (Phase 0)**
- Why `fy`/`fp` can't be used for periods (one filing labels three fiscal years `fy: 2026`).
- Why the rate limiter is a capacity-1 token bucket (no burst can exceed 8 in any second).
- What `frame` is (SEC's calendar-aligned pick for a period), and why it labels AAPL's 52/53-week quarters with calendar quarters.
- Why `Revenues` beats the ASC 606 tag (WMT total revenues vs net sales).

**Next:** Phase 1: SEC client tests, universe, extract, flatten, backfill, fixture.
