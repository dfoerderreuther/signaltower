# Signal Tower

![Signal Tower demo: starting a project and working with it on the board](doc/signaltower-demo-captions.gif)

**Your agents, on one board.** Signal Tower is the control room for agent orchestration and development
processes: connect Claude Code, GitHub Copilot, OpenRouter models and shell jobs, say when each one runs,
and step in exactly where you want to.

- **See the whole process.** Agents, scripts, servers and triggers on one board, per project.
- **Chain anything.** After a run, on a schedule, when files change, when you approve something.
- **Stay in charge.** Documents land in your inbox. Approve, send back or reject, from desk or phone.
- **Just ask.** The built-in assistant sets up and changes your process with you.
- **Keep it yours.** It runs on your machine, and each project's setup lives in plain files you can version.

## Try it in a few minutes

You need Node 22.19+ or 24.11+, [uv](https://docs.astral.sh/uv/), git, `curl`, `lsof`, and the `claude` CLI,
signed in.

```bash
git clone https://github.com/dfoerderreuther/signaltower.git
cd signaltower
./start.sh          # installs what is missing and starts; ./stop.sh ends it
```

Open the address it prints (**http://localhost:8700** unless that port is taken) and sign in as **admin / admin** (you pick a new password right away).

Then: **New project → From template → Web App**. You get a React app, a Cloudflare Worker and a working
development process around them:

**Intake** (tell it what you want) → **you approve** → **Implementation** → **Tests** → **you review** → **Commit**

Every Monday an improvement agent suggests what to do next. It is a starting point: make the process
your own.

## Use it for your work

Start from a template, check out a GitHub repository, or begin with an empty folder. Build the process
your team already has, or the one you always wanted: development, reviews, releases, content, reports.

## Learn more

[Reference](doc/reference.md): setup, HTTPS and running at boot, users and roles, nodes and triggers, the
assistant, templates, security and private data.

## License

[MIT](LICENSE)

## Security

Signal Tower runs code on your machine, on purpose:

- Agents, shell jobs and the assistant act with the rights of the user running Signal Tower. The assistant
  and many agents run commands without asking first.
- Everyone you give an Admin or User account can do the same.
- The first login is `admin / admin`; you have to change the password when you first sign in.
- With `PUBLIC_HOST` set, dev servers started by shell nodes can be reachable by others on your network.

Run it on a machine and network you trust, and don't expose it to the internet. It comes without warranty,
see the license.
