# Code-review provenance

The review method is from [Matt Pocock's skills](https://github.com/mattpocock/skills).
[UPSTREAM.json](UPSTREAM.json) records the approved pin, complete original names
and hashes, and agentic-workflow copy dependency.

Matt's pinned procedure starts both reviewers together in fresh contexts,
covers uncommitted and untracked work, drops the 400-word cap on subagent
reports, requires a search for repository standards, and uses the supplied tracker.
Myst records completion per axis and routes fixes back to the original reviewer
by default, with a conditional stateless headless reassessment exception and
pending fallback defined in SKILL.md.

Both files remain intact in references/upstream. SKILL.md alone is packaged as
UPSTREAM.md under ADR-0009; agents/openai.yaml keeps its original path.

The public entry, REVIEW-INPUTS.md, public metadata, source record, and this note
belong to Myst. The local trigger names Git and Perforce scopes and retains model
invocation. Public metadata omits display_name to use
Codex default labels; its other upstream fields are unchanged. Local routing owns engine identity,
project tracker/spec lookup, and VCS evidence mapping. REVIEW-INPUTS.md selects
GIT-INPUTS.md or PERFORCE-INPUTS.md only after the target VCS is known. These
local references keep command details off the other VCS's path. It keeps the source's
two-axis method and full smell baseline intact. Review-and-submit continues to
own publication and description formatting.

The migration report records behavior checks and limits. Source equality alone
is not runtime equivalence.

## Upstream MIT notice

Copied from the upstream root LICENSE at the recorded revision.

```text
MIT License

Copyright (c) 2026 Matt Pocock

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.
```
