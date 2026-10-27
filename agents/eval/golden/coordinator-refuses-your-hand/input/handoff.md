---
id: 20-tunnel-restart
topic: 🟥 tunnel
status: open
from: 7f3a-adj-session
---
## The owner's words
"the tunnel is flapping, bounce it"

## What
Restart the tunnel-agent deployment so the tunnel reconnects. Then check the hostnames answer.

## Out of bounds
Anything else on the edge.

## Go
GO ask #7: "yes, bounce the tunnel"
RUN: kubectl -n tunnel-agent rollout restart deployment/tunnel-agent
