# Product of one factory run

Team: TEAM (fill in before delivery). Track: TRACK. Stage reached: N (fill in from the REPORT).

Built by a band of four seats (lead, builder, verifier, auditor) from one human message per run.
How to read this repository:
- FACTORY.md: how the factory works, its design choices and their cost, and what this run measured.
- mandates/: what each seat was told (mandates_src/: their shared block and its sync); tools/: what the seats ran; setup/: what the operator ran (STANDUP.md, CHECKLIST.md).
- room.json: the room, downloaded whole from Band; usage.json: tokens per model; incidents.log: the operator's actions.
- stage-N/: one complete service per stage, each with its Dockerfile and RUN.md; verification/ and audit/: the seats' evidence.
