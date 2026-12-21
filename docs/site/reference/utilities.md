---
description: "Helper utilities in AlmaAPITK: TSV output and citation metadata enrichment for resource-sharing requests."
---

# Utilities

Source code: [`utils/tsv_generator.py`](https://github.com/hagaybar/AlmaAPITK/blob/main/src/almaapitk/utils/tsv_generator.py) and [`utils/citation_metadata.py`](https://github.com/hagaybar/AlmaAPITK/blob/main/src/almaapitk/utils/citation_metadata.py) on GitHub.

## TSVGenerator

::: almaapitk.utils.tsv_generator.TSVGenerator

## Citation metadata

Helpers used by `ResourceSharing.create_lending_request_from_citation` to
enrich requests from PubMed (PMID) or Crossref (DOI).

::: almaapitk.utils.citation_metadata.enrich_citation_metadata

::: almaapitk.utils.citation_metadata.CitationMetadataError
