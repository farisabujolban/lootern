# Parser dependency notices

pglast 7.21 declares `GPL-3.0-or-later` in its installed package metadata.
The [upstream source archive](https://files.pythonhosted.org/packages/5c/81/e98770d1505aeaba2f054d2a60fba27c184815a63c2869ef469aaba74db9/pglast-7.21.tar.gz)
has SHA-256 `3354b2071095aac08ec96d63d168b53a16281c873064ab49ab55eed0d8bfd3b6`.
Upstream identifies Lele Gaifax as its author. The copied
[GNU GPL version 3](pglast-GPL-3.0.txt) is the license text for that declaration;
the declaration also permits later versions.

The bundled libpg_query has its own [BSD notice](libpg-query-LICENSE.txt), copied
unchanged from that source archive. Its vendored PostgreSQL source carries the
[PostgreSQL notice](postgresql-COPYRIGHT.txt), copied unchanged from the PostgreSQL 17 upstream COPYRIGHT file.
These notices enter the local runtime image at `/usr/share/licenses/lootern`.
The installed pglast metadata remains in the Python environment.

Before external image distribution, resolve compatible application licensing and
provide the corresponding source and notices required for the combined delivery.
Local verification does not establish external distribution readiness. This
notice does not assign a license to Lootern's own source. The
[tool design](../design/chat-application.md#implemented-sql-policy-v1) owns the
runtime policy and release boundary.
