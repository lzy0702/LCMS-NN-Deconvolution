# A server version behind IIS

This is a design, not an implementation: nothing in this document is built yet. It describes how
the browser front end can be served from a Windows server that reads the runs from folders
configured on it and does the processing there, and it ends with the information needed before
any of it is written.

## What exists already

The page never talks to the engine directly. Everything goes through one object, `LCMS.api`
(`web/app/src/bridge.js`), whose methods are `boot`, `methods`, `settings`, `openRun`, `process`,
`target`, `targetLibrary`, `targetRows`, `matchTarget`, `finalResults`, `exportFile`, `stats` and
`logs`, plus a viewer handle `LCMS.view` (`chromatograms`, `eic`, `spectrum`, `scanAt`,
`sumSpectrum`, `heatmap`, `tic`). Two implementations of that object already exist:

- `bridge.js`, which runs the package inside Pyodide in a Web Worker, and
- `mock_api.js`, the stand-in engine the page tests run against (`?mock=1`).

On the Python side each of those calls is one method of `lcmsdeconv.web.api.Session`, dispatched
by `lcmsdeconv.web.worker_entry.call(op, args_json)` (`methods`, `settings`, `open_run`,
`viewstore`, `process`, `target`, `match_target`, `final_results`, `export`). The same dispatch
runs natively - the test suite drives it that way, outside Pyodide.

So the server version is a third implementation of the same boundary: a `server_api.js` that
calls HTTP endpoints, and a small web service that calls `Session` on the server. No page code,
no engine code and no result format has to change.

## Shape

```
browser ──HTTP──> IIS ──HttpPlatformHandler──> python -m lcmsdeconv.server (FastAPI + uvicorn)
   │                │                                   │
   │                └── serves the static page           ├── Session per open run (LRU)
   │                    (the same folder as the          └── a job queue: one process per job
   │                     Pyodide build, minus
   │                     vendor/pyodide)
   └── server_api.js implements LCMS.api over fetch
```

**Why HttpPlatformHandler.** IIS starts and supervises one process, passes it a port in
`%HTTP_PLATFORM_PORT%` and proxies every request to it. It needs no WSGI/ASGI module in IIS, it
restarts the process when it dies, and it keeps the Windows authentication token on the forwarded
request. The alternative, Application Request Routing plus URL Rewrite in front of a service
started by NSSM or a Windows service wrapper, works as well and is the better choice if the
engine must keep running when IIS recycles; it is more moving parts.

**Why FastAPI.** The front end wants streaming progress and file uploads, and the engine is
synchronous CPU-bound Python. FastAPI (with uvicorn) gives both without threads in the handlers:
every engine call goes to a process pool, the handler awaits it. Flask with waitress would do for
everything except progress streaming.

## Endpoints

| Method | Path | What |
| --- | --- | --- |
| GET | `/api/boot` | versions, the configured roots, the user's name and rights |
| GET | `/api/methods` | the bundled methods (`Session.methods`) |
| POST | `/api/settings` | the settings table of a method (`Session.settings`) |
| GET | `/api/files?root=<name>&path=<rel>` | one folder's entries: name, size, modified, kind |
| POST | `/api/runs` | open a run: `{root, path}` or an uploaded file; returns a run id and the `RunInfo` |
| POST | `/api/runs/{id}/process` | start a job; returns a job id |
| GET | `/api/jobs/{id}` | state, stage, percent, the log lines since a cursor |
| GET | `/api/jobs/{id}/result` | the bundle the page's results page reads |
| POST | `/api/runs/{id}/view` | one viewer request (`chromatograms`, `eic`, `spectrum`, ...) |
| POST | `/api/target` | a target's theoretical values (`Session.target`) |
| GET | `/api/target/library` | the target library (`Session.target_library`) |
| POST | `/api/target/match` | compare a target with a result |
| POST | `/api/final-results` | the final table from a review (`Session.final_results`) |
| POST | `/api/export` | one export file; returns it as a download |
| GET/PUT | `/api/reviews/{run}` | the review file, kept on the server beside the result |

Progress: poll `/api/jobs/{id}` once a second. Server-sent events are nicer but need response
buffering off along the whole chain, which is one more thing to get right on IIS; polling a job
row costs nothing and survives a proxy that buffers.

Viewer latency is the one real difference from the Pyodide version. There the raw file is in the
browser and a drag over the chromatogram is answered from memory; here every spectrum is a round
trip. The server keeps the opened run's index in memory per run id (an LRU of a few runs, dropped
after an idle timeout), and the page debounces as it already does; on a LAN that is a few tens of
milliseconds per request. Runs stay opened per user so that two people looking at the same file
do not fight over one index.

## Jobs

One processing job is one `Session.process` call. The engine holds the GIL and uses one core
well, so jobs run in a `ProcessPoolExecutor` with `cores - 1` workers; the queue, the job rows and
their logs live in a SQLite file under the results root (WAL mode, one writer). Each job writes
its outputs to `<results root>/<user>/<run name>-<timestamp>/`, exactly what
`lcmsdeconv process --out` writes, so a result folder is readable by the desktop program and by
`lcmsdeconv evaluate`. A job that dies takes its worker with it and is marked failed with the
error shape the page already shows (`E_INPUT`, `E_READ`, `E_MEM`, ...).

## Configuration

One YAML file next to the service, e.g. `C:\ProgramData\lcmsdeconv\server.yaml`:

```yaml
roots:
  - name: 质谱数据            # shown in the picker
    path: \\fileserver\MS-Data
    writable: false
  - name: 本机数据
    path: D:\MS-Data
    writable: false
results:
  path: D:\lcmsdeconv-results
  keep_days: 180
limits:
  workers: 3                  # processes that may run jobs at once
  max_upload_mb: 2048
  run_idle_minutes: 30        # an opened run's index is dropped after this
auth:
  mode: windows               # windows | anonymous
  allow: ["DOMAIN\\MS-Users"] # groups that may use the service at all
```

Every path the page sends is resolved against a named root and refused if the resolved path
leaves it (`Path.resolve()` then `is_relative_to`), so no `..` and no absolute path can reach
outside. Symlinks and junctions are resolved before the check.

## Authentication

With `auth.mode: windows`, IIS does Windows Authentication, anonymous authentication is off, and
HttpPlatformHandler forwards the authenticated name; the service reads it from `REMOTE_USER` (or
`LOGON_USER`) and uses it for the results folder, the review files' reviewer field and the
`allow` check. The app pool identity (or a group-managed service account) needs read access to
the data roots and write access to the results root - a UNC root will not work under the default
`ApplicationPoolIdentity`.

## Deployment sketch

1. Install Python x64 and the HttpPlatformHandler module on the server.
2. `py -3 -m venv C:\lcmsdeconv\venv` and `pip install lcmsdeconv[server]` (an offline wheel
   bundle if the server has no internet).
3. Put the static page under the site root and the `web.config` below beside it.
4. Write `server.yaml`, grant the app pool identity its folder rights, restart the site.

```xml
<configuration>
  <system.webServer>
    <handlers>
      <add name="httpPlatformHandler" path="api/*" verb="*"
           modules="httpPlatformHandler" resourceType="Unspecified" />
    </handlers>
    <httpPlatform processPath="C:\lcmsdeconv\venv\Scripts\python.exe"
                  arguments="-m lcmsdeconv.server --port %HTTP_PLATFORM_PORT%"
                  stdoutLogEnabled="true" stdoutLogFile="C:\lcmsdeconv\logs\service"
                  requestTimeout="00:20:00" startupTimeLimit="120" />
  </system.webServer>
</configuration>
```

Static files keep being served by IIS itself; only `/api/*` goes to Python.

## What this does not change

The Pyodide page stays as it is and stays the fallback: it is the only version that works with no
server at all, and the only one where the data never leaves the analyst's machine. Both read and
write the same result folders, review files and exports, so a run processed on the server can be
reviewed in either.

## Before this can be written

The design above has choices in it that depend on the server, and these are the questions whose
answers change the work:

1. **Windows Server and IIS version**, and whether HttpPlatformHandler (or ARR with URL Rewrite)
   may be installed. 2016 and later are fine; 2012 R2 limits the choice of Python version.
2. **May Python be installed on the server**, and which version? If not, the service has to ship
   as a self-contained executable (PyInstaller), which is a different build and a bigger one.
3. **Authentication**: is the server domain-joined and should it use Windows Authentication, or is
   it an intranet host where anonymous access is acceptable? Which groups should be allowed, and
   should different groups see different folders?
4. **The data folders**: their paths (local or UNC), whether they are read-only, roughly how many
   files and how large, and whether the folder layout carries meaning (project, instrument, date)
   that the picker should show.
5. **Where results may be written**, how long they are kept, and whether they must be backed up or
   kept out of a backup.
6. **Concurrency**: how many people would use it at once, how many cores and how much RAM the
   server has, and how long a queue wait is acceptable. A 30-minute run on a four-core server is a
   different service from a two-minute run.
7. **Internet access from the server** for `pip`, or an offline wheel bundle.
8. **HTTPS**: is there a certificate and a host name, or is it plain HTTP inside the network?
9. **Reports**: should the server generate the PDF/Word reports too? Then the Chinese fonts have
   to be installed on it.
10. **Who administers the server** - whether we can install a module, create an app pool and grant
    folder rights, or whether every such step has to be handed over as instructions.

Until 1, 2, 3 and 4 are answered there is nothing to build that would not be guesswork.
