# papers-rss

RSS feeds of new [bioRxiv](https://www.biorxiv.org/) preprints on antibody informatics, protein
language models and structure prediction, updated daily from [Europe PMC](https://europepmc.org/).

- People: https://raw.githubusercontent.com/aretasg/papers-rss/main/people.xml
- Topics: https://raw.githubusercontent.com/aretasg/papers-rss/main/topics.xml

To change the authors or topics, edit `PEOPLE` or `TOPICS` in `biorxiv_feeds.py`. The feeds update
when the change is pushed. To see what they would match first: `python3 biorxiv_feeds.py --check`

Not affiliated with bioRxiv or Europe PMC.
