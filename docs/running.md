# Running it

It needs Python 3 and no other packages.

## Repeating the test

```
python3 callfaq.py test payroll coffee tutoring
```

This uses the AI replies saved in the repository, so it doesn't need an API key. If you change the calls or the instructions, the tool asks for an OpenAI key.

## Using the review page

```
python3 callfaq.py add batch-1
python3 callfaq.py review
```

This builds the FAQ from the first 40 payroll calls and opens a page on your own computer where you can merge repeats and approve answers.

## Connecting HubSpot

Create a service key in HubSpot. The tool asks for it each time and doesn't save it.

| Command | What it does | What the key needs |
|---|---|---|
| `python3 callfaq.py add-hubspot` | Reads new calls | Read access to contacts and call transcripts |
| `python3 callfaq.py faq-to-hubspot` | Saves the FAQ as a draft article | Read and write access to knowledge base articles |

The second command only writes to the account named in a file called `.hubspot-account`. The file holds three IDs, each on its own line: the account, the knowledge base and, if the knowledge base is private, the access group. For now it only accepts HubSpot test accounts.

HubSpot's knowledge base API was in beta when this was built. For reps to open a private article, the company has to connect its sign-in to HubSpot or invite each rep as a member. The test account has neither, so I checked the article as a draft.
