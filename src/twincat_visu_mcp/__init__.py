"""twincat-visu-mcp: generate, lint and learn TwinCAT visualisation files.

Backends
    te2000  TwinCAT HMI (TE2000 / TF2000, .view / .content / .usercontrol)  - build, check, examples, patterns
    tf1800  TwinCAT 3 PLC HMI (.TcVIS)                                      - read, search and diff only

Design rules
    * The server is deterministic: it generates, checks and records. It does not guess.
    * Anything that changes the rule set (lessons, verified controls) is only ever
      *proposed* through MCP tools. Promotion is a CLI action taken by a human.
"""

__version__ = "0.6.1"
