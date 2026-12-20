# pranavambekar.github.io

Personal site of [Pranav Ambekar](https://www.linkedin.com/in/pranav-a-a029921b1/): open-source tools
and write-ups on AI infrastructure, cost and reliability. Live at https://pranavambekar.github.io.

Code for the projects lives in [cloud-native](https://github.com/PranavAmbekar/cloud-native).

## Editing

- Site data (projects, article list, links): `content/site.json`
- Articles: `content/writing/<slug>.md`, images in `writing/<slug>/`
- Build: `pip install markdown==3.9 && python3 build.py`, then commit the generated HTML.
  CI fails if the committed HTML is out of date.
