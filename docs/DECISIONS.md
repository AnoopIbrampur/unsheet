# Decisions

| Decision | Reason |
| --- | --- |
| Python standard library, SQLite, browser-native JavaScript | Runs from a clean Python install. The starting sandbox lacked registry access, and this keeps local setup independent of network access. |
| Loopback-only service | Matches the local single-user data and trust model. |
| Typed, validated JSON transformations | Makes review, versioning, execution, and export use the same semantics. |
| Local provider is the default | All demos and core workflows are available without a key or cost. OpenAI requires explicit configuration and recording consent. |
| Independent expected outputs | Detects incorrect transformations even when the engine reports successful execution. |
| SQLite stores workbook sources and run outputs | Keeps worksheet switching, report retrieval, and version history local. Database size is a production concern. |
| Private GitHub repository | The founder requested repository creation and pushing. Private visibility avoids publishing the initial product without a separate visibility decision. |
| Repository-scoped Git author name | The authenticated GitHub login supplied the missing local author name. The preconfigured Git email and global settings were retained. |
