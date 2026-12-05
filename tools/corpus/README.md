# Corpus tools

Scripts that found and measured public TwinCAT HMI projects on GitHub (December 2026: 387 repositories,
51 of them on TE2000 1.14 with 641 pages). The server's linter was calibrated on those pages with
`tools/calibrate.py`. Nothing here is needed to run the server.

    set GITHUB_TOKEN=...                      (fine-grained token, public repositories, read only)
    python discover.py work                   GitHub code search -> work/discovery.json
    python analyze.py work --workers 8        shallow clone + parse -> work/repos.json, work/corpus/
    python aggregate.py work                  -> work/repo_list.csv|md, work/findings.md, work/corpus_summary.json

To only download the page files of those repositories for the server's example search, none of the above is
needed: `python -m twincat_visu_mcp examples-fetch <folder>` reads the list shipped with the server
(`corpus_repos.json`) and uses plain git.

Notes
* `analyze.py` never checks out `Server/` folders and needs no GitHub API access (licence is read from each
  repository's own LICENSE file). Use `FULL_CLONE=1` for very large repositories.
* Most of those repositories carry no licence. Keep the cloned corpus and the reports on your own PC;
  do not commit them to this repository.
