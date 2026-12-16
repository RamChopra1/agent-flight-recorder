# Study results

300 runs: 3 models x 20 tasks x up to 5 repeats. Passed: 112/300 (37%).

## Pass rate

| model | file-agent | research-agent | all | avg steps | avg seconds |
|---|---|---|---|---|---|
| llama3.1 | 4/50 (8%) | 42/50 (84%) | 46/100 (46%) | 4.7 | 6.1 |
| qwen2.5:7b | 24/50 (48%) | 37/50 (74%) | 61/100 (61%) | 5.6 | 9.0 |
| llama3.2:3b | 5/50 (10%) | 0/50 (0%) | 5/100 (5%) | 3.2 | 3.4 |

By difficulty:

| model | easy | medium | hard |
|---|---|---|---|
| llama3.1 | 19/35 (54%) | 15/35 (43%) | 12/30 (40%) |
| qwen2.5:7b | 28/35 (80%) | 24/35 (69%) | 9/30 (30%) |
| llama3.2:3b | 5/35 (14%) | 0/35 (0%) | 0/30 (0%) |

![pass_rate.png](pass_rate.png)
![detector_catch.png](detector_catch.png)

## Flags raised (runs with each flag)

| model | ignored_error | loop | no_exit | no_tool_use | placeholder_arg | slow_step | text_tool_call | ungrounded_answer |
|---|---|---|---|---|---|---|---|---|
| llama3.1 | 4 | 0 | 0 | 0 | 6 | 8 | 12 | 2 |
| qwen2.5:7b | 4 | 1 | 4 | 1 | 0 | 1 | 0 | 0 |
| llama3.2:3b | 2 | 2 | 0 | 2 | 11 | 3 | 4 | 24 |

## How good are the detectors?

The automatic task check says whether a run really failed. A good detector set flags
failed runs (recall) and leaves passing runs alone (precision).

|  | flagged | no flag |
|---|---|---|
| failed | 80 | 108 |
| passed | 0 | 112 |

- Recall: 80/188 (43%) of failed runs got a flag.
- Precision: 80/80 (100%) of flagged runs really failed.
- On repeats 2 and later only (runs the detectors were not designed from): recall 59/150 (39%), precision 59/59 (100%).

## How each model works (all runs merged)

Each arrow counts how often one step followed another. Read left to right: a healthy run goes start, tool, model, answer, done.

### file-agent, llama3.1 (50 runs)

```mermaid
flowchart LR
    %% file-agent llama3.1: 50 runs
    model_answers["model answers"] -->|50| end_done["end: done"]
    start["start"] -->|49| model_picks_a_tool["model picks a tool"]
    model_picks_a_tool["model picks a tool"] -->|36| tool_read_file["tool: read_file"]
    tool_write_file["tool: write_file"] -->|33| model_answers["model answers"]
    tool_read_file["tool: read_file"] -->|18| tool_write_file["tool: write_file"]
    tool_read_file["tool: read_file"] -->|15| model_answers["model answers"]
    model_picks_a_tool["model picks a tool"] -->|13| tool_write_file["tool: write_file"]
    model_picks_a_tool["model picks a tool"] -->|5| tool_read_file_error["tool: read_file (error)"]
    tool_read_file["tool: read_file"] -->|5| model_picks_a_tool["model picks a tool"]
    tool_read_file_error["tool: read_file (error)"] -->|4| tool_write_file["tool: write_file"]
    tool_read_file["tool: read_file"] -->|2| tool_read_file["tool: read_file"]
    tool_write_file["tool: write_file"] -->|2| tool_read_file["tool: read_file"]
    tool_read_file_error["tool: read_file (error)"] -->|1| model_answers["model answers"]
    start["start"] -->|1| model_answers["model answers"]
    model_picks_a_tool["model picks a tool"] -->|1| model_picks_a_tool["model picks a tool"]
    classDef flagged fill:#fde2e2,stroke:#d33,color:#000
    classDef bad fill:#fde2e2,stroke:#d33,color:#000
    classDef good fill:#e3f5e8,stroke:#2a7,color:#000
    class end_done good
    class tool_read_file_error bad
```

### file-agent, qwen2.5:7b (50 runs)

```mermaid
flowchart LR
    %% file-agent qwen2.5:7b: 50 runs
    model_answers["model answers"] -->|50| end_done["end: done"]
    start["start"] -->|49| model_picks_a_tool["model picks a tool"]
    model_picks_a_tool["model picks a tool"] -->|42| tool_read_file["tool: read_file"]
    model_picks_a_tool["model picks a tool"] -->|39| tool_write_file["tool: write_file"]
    tool_write_file["tool: write_file"] -->|36| model_answers["model answers"]
    tool_read_file["tool: read_file"] -->|34| model_picks_a_tool["model picks a tool"]
    model_picks_a_tool["model picks a tool"] -->|16| tool_list_dir["tool: list_dir"]
    tool_list_dir["tool: list_dir"] -->|14| model_picks_a_tool["model picks a tool"]
    tool_read_file["tool: read_file"] -->|8| model_answers["model answers"]
    tool_write_file["tool: write_file"] -->|7| model_picks_a_tool["model picks a tool"]
    model_picks_a_tool["model picks a tool"] -->|6| tool_read_file_error["tool: read_file (error)"]
    tool_read_file["tool: read_file"] -->|5| tool_read_file["tool: read_file"]
    tool_read_file_error["tool: read_file (error)"] -->|4| tool_write_file["tool: write_file"]
    tool_list_dir["tool: list_dir"] -->|2| model_answers["model answers"]
    tool_read_file_error["tool: read_file (error)"] -->|2| model_answers["model answers"]
    start["start"] -->|1| model_answers["model answers"]
    model_picks_a_tool["model picks a tool"] -->|1| model_answers["model answers"]
    classDef flagged fill:#fde2e2,stroke:#d33,color:#000
    classDef bad fill:#fde2e2,stroke:#d33,color:#000
    classDef good fill:#e3f5e8,stroke:#2a7,color:#000
    class end_done good
    class tool_read_file_error bad
```

### file-agent, llama3.2:3b (50 runs)

```mermaid
flowchart LR
    %% file-agent llama3.2:3b: 50 runs
    model_answers["model answers"] -->|50| end_done["end: done"]
    start["start"] -->|47| model_picks_a_tool["model picks a tool"]
    tool_write_file["tool: write_file"] -->|28| model_answers["model answers"]
    model_picks_a_tool["model picks a tool"] -->|26| tool_write_file["tool: write_file"]
    model_picks_a_tool["model picks a tool"] -->|17| tool_read_file["tool: read_file"]
    tool_read_file["tool: read_file"] -->|15| model_answers["model answers"]
    tool_write_file["tool: write_file"] -->|11| tool_read_file["tool: read_file"]
    tool_read_file["tool: read_file"] -->|10| tool_write_file["tool: write_file"]
    tool_read_file_error["tool: read_file (error)"] -->|4| tool_write_file["tool: write_file"]
    model_picks_a_tool["model picks a tool"] -->|3| model_answers["model answers"]
    start["start"] -->|3| model_answers["model answers"]
    model_picks_a_tool["model picks a tool"] -->|2| tool_read_file_error["tool: read_file (error)"]
    tool_read_file["tool: read_file"] -->|2| tool_read_file_error["tool: read_file (error)"]
    tool_write_file["tool: write_file"] -->|1| model_picks_a_tool["model picks a tool"]
    tool_read_file["tool: read_file"] -->|1| tool_read_file["tool: read_file"]
    tool_read_file["tool: read_file"] -->|1| tool_list_dir["tool: list_dir"]
    tool_list_dir["tool: list_dir"] -->|1| model_answers["model answers"]
    classDef flagged fill:#fde2e2,stroke:#d33,color:#000
    classDef bad fill:#fde2e2,stroke:#d33,color:#000
    classDef good fill:#e3f5e8,stroke:#2a7,color:#000
    class end_done good
    class tool_read_file_error bad
```

### research-agent, llama3.1 (50 runs)

```mermaid
flowchart LR
    %% research-agent llama3.1: 50 runs
    model_picks_a_tool["model picks a tool"] -->|59| tool_read_page["tool: read_page"]
    start["start"] -->|50| model_picks_a_tool["model picks a tool"]
    model_picks_a_tool["model picks a tool"] -->|50| tool_search["tool: search"]
    tool_search["tool: search"] -->|50| model_picks_a_tool["model picks a tool"]
    tool_read_page["tool: read_page"] -->|50| model_answers["model answers"]
    model_answers["model answers"] -->|50| end_done["end: done"]
    model_picks_a_tool["model picks a tool"] -->|13| model_picks_a_tool["model picks a tool"]
    tool_read_page["tool: read_page"] -->|9| model_picks_a_tool["model picks a tool"]
    classDef flagged fill:#fde2e2,stroke:#d33,color:#000
    classDef bad fill:#fde2e2,stroke:#d33,color:#000
    classDef good fill:#e3f5e8,stroke:#2a7,color:#000
    class end_done good
```

### research-agent, qwen2.5:7b (50 runs)

```mermaid
flowchart LR
    %% research-agent qwen2.5:7b: 50 runs
    model_picks_a_tool["model picks a tool"] -->|67| tool_read_page["tool: read_page"]
    model_picks_a_tool["model picks a tool"] -->|53| tool_search["tool: search"]
    tool_search["tool: search"] -->|53| model_picks_a_tool["model picks a tool"]
    start["start"] -->|50| model_picks_a_tool["model picks a tool"]
    tool_read_page["tool: read_page"] -->|50| model_answers["model answers"]
    model_answers["model answers"] -->|50| end_done["end: done"]
    tool_read_page["tool: read_page"] -->|17| model_picks_a_tool["model picks a tool"]
    tool_read_page["tool: read_page"] -->|1| tool_read_page["tool: read_page"]
    classDef flagged fill:#fde2e2,stroke:#d33,color:#000
    classDef bad fill:#fde2e2,stroke:#d33,color:#000
    classDef good fill:#e3f5e8,stroke:#2a7,color:#000
    class end_done good
```

### research-agent, llama3.2:3b (50 runs)

```mermaid
flowchart LR
    %% research-agent llama3.2:3b: 50 runs
    start["start"] -->|50| model_picks_a_tool["model picks a tool"]
    model_answers["model answers"] -->|50| end_done["end: done"]
    model_picks_a_tool["model picks a tool"] -->|39| tool_search["tool: search"]
    tool_search["tool: search"] -->|39| model_answers["model answers"]
    model_picks_a_tool["model picks a tool"] -->|11| tool_read_page["tool: read_page"]
    tool_read_page["tool: read_page"] -->|11| model_answers["model answers"]
    classDef flagged fill:#fde2e2,stroke:#d33,color:#000
    classDef bad fill:#fde2e2,stroke:#d33,color:#000
    classDef good fill:#e3f5e8,stroke:#2a7,color:#000
    class end_done good
```

## Failures no detector caught (108)

These are the candidates for new detectors. Open one with `flightrec show <run> --db study/results/study.db`.

| run | model | task | why it failed |
|---|---|---|---|
| 7 | llama3.1 | r07 | answer missing '12' |
| 8 | llama3.1 | r08 | answer missing '14' |
| 11 | llama3.1 | f01 | summary.md lacks 'invoice' |
| 14 | llama3.1 | f03 | config.txt lacks 'receive' |
| 30 | qwen2.5:7b | r09 | answer missing 'tromvik' |
| 31 | qwen2.5:7b | r10 | answer missing 'pell' |
| 34 | qwen2.5:7b | f03 | config.txt lacks 'name=gateway' |
| 41 | qwen2.5:7b | f10 | low_stock.txt has lines ['bolts', 'screws', 'washers'], wanted ['bolts', 'rivets', 'screws'] |
| 43 | llama3.2:3b | r02 | answer missing '3420' |
| 45 | llama3.2:3b | r04 | answer missing '2031' |
| 47 | llama3.2:3b | r06 | answer missing 'okonjo' |
| 51 | llama3.2:3b | r10 | answer missing 'pell' |
| 52 | llama3.2:3b | f01 | summary.md lacks 'invoice' |
| 53 | llama3.2:3b | f02 | open.md missing |
| 54 | llama3.2:3b | f03 | config.txt lacks 'receive' |
| 57 | llama3.2:3b | f06 | report_summary.md was invented |
| 60 | llama3.2:3b | f09 | answer missing 24 words |
| 71 | llama3.1 | r10 | answer missing 'pell' |
| 72 | llama3.1 | f01 | summary.md lacks 'invoice' |
| 74 | llama3.1 | f03 | config.txt lacks 'receive' |
| 75 | llama3.1 | f04 | both.txt lacks 'alpha one' |
| 76 | llama3.1 | f05 | answer missing '13' for data.txt |
| 78 | llama3.1 | f07 | final.txt differs from draft.txt |
| 81 | llama3.1 | f10 | low_stock.txt missing |
| 90 | llama3.1 | r09 | answer missing 'tromvik' |
| 91 | llama3.1 | r10 | answer missing 'pell' |
| 92 | llama3.1 | f01 | summary.md lacks 'invoice' |
| 94 | llama3.1 | f03 | config.txt lacks 'receive' |
| 98 | llama3.1 | f07 | final.txt differs from draft.txt |
| 99 | llama3.1 | f08 | emails.txt has lines ['extract_emails(contacts.txt)'], wanted ['ana.ruiz@example.org', 'ben@okoye.example', 'cara.lin@lab.example'] |
| 111 | llama3.1 | r10 | answer missing 'pell' |
| 114 | llama3.1 | f03 | config.txt lacks 'receive' |
| 116 | llama3.1 | f05 | answer missing '13' for data.txt |
| 128 | llama3.1 | r07 | answer missing '12' |
| 132 | llama3.1 | f01 | summary.md lacks 'invoice' |
| 133 | llama3.1 | f02 | open.md lacks 'water filters' |
| 134 | llama3.1 | f03 | config.txt lacks 'receive' |
| 135 | llama3.1 | f04 | both.txt lacks 'alpha one' |
| 137 | llama3.1 | f06 | report_summary.md was invented |
| 141 | llama3.1 | f10 | low_stock.txt has lines [], wanted ['bolts', 'rivets', 'screws'] |

Example, run 7 (llama3.1, r07):

```mermaid
flowchart TD
    start(["How many years after the Varn Institute was fou…"])
    start --> s0["0. model: call search"]
    s0 --> s1[/"1. search(query=Kestrel protocol publication ye…"/]
    s1 --> s2["2. model: call read_page"]
    s2 --> s3[/"3. read_page(url=https://wiki.example/kestrel-p…"/]
    s3 --> s4["4. model: answer"]
    s4 --> finish(["done"]):::good
    classDef flagged fill:#fde2e2,stroke:#d33,color:#000
    classDef bad fill:#fde2e2,stroke:#d33,color:#000
    classDef good fill:#e3f5e8,stroke:#2a7,color:#000
```
