# Input resource limits implementation plan

> Execution: use superpowers:executing-plans, keep the current owner; no commit or push.

Goal: Apply the user's approved provisional XML 50/100 MiB and expanded data 10/20 GiB warning/stop thresholds, configurable in VS Code, without buffering large data files.

Architecture: A Python input policy validates limits and ZIP metadata, reads XML with a bounded reader, and checks actual streamed expansion. Rendering and Excel definitions do not extract data. The extension receives a confirmation-required response before processing warning-sized inputs and repeats only after native confirmation. Hard limits always apply, including after confirmation.

Constraints: pip only; Python >=3.14.10; lxml==6.2.1; no HTTP; separate Python/VSIX; retain exclusive outputs; preserve existing user changes and input files. Defaults are provisional project settings, not Tableau guarantees. Current 32 MiB response/120-second limits remain separate.

- [x] Add `twbpatch/input_limits.py` and regression tests for boundaries, configurable thresholds, bounded XML reads, ZIP actual expansion and invalid settings/paths. No huge fixture allocations.
- [x] Integrate parser/workbook with optional limits and metadata-only TWBX reads; reject DTD/entity expansion; retain normal package save compatibility and clean failed extraction.
- [x] Stream attachment preparation/publication instead of reading entire files. Test conflict/partial cleanup and no unbounded data reads.
- [x] Add backend confirmation/limits protocol and native VS Code settings/dialog. Test warning proceed/cancel, hard-limit rejection and settings forwarding.
- [x] Run relevant Python/Node tests then full suites, update setup/spec documentation, build/install the Python wheel and VSIX. Save verification evidence.

Review focus: exact threshold equality; metadata/file changes between inspection and read; confirmation cannot bypass a hard limit; XML-only paths leave no extracted data; staged TWBX-to-TWB remains reachable; existing files are preserved on failures; invalid numeric settings never disable protection.

## Verification ledger

- Defaults and tiny-boundary fixtures, ZIP unsafe paths/reserved devices, actual streamed-byte limit, confirmation/cancel and hard-stop after confirmation, metadata-only read/save guard, file conflict and partial cleanup all covered.
- Full Python suite: 656 passed. Final cleanup-directory guard: focused input suite 18 passed. Native and isolated installed-backend Node suite: 8 passed, 0 skips.
- Ruling: expanded-data budget applies to actual ZIP extraction; generated output size is checked against free disk and copied in chunks. Existing template image byte model is retained; this task does not claim support for arbitrarily large images or an OS memory sandbox.
- Temporary/staged/final copies are budgeted by drive. The preflight estimate is supplemented by disk checks immediately before final output.
- No multi-GiB payload was allocated for testing. The 10/20 GiB boundary uses scaled byte-budget fixtures and default-value assertions; real workload load testing remains a separate decision.
- Python 0.1.8 and VSIX 0.1.4 built. No commit or push. Existing uv.lock remains a legacy snapshot and is not used by pip setup.
