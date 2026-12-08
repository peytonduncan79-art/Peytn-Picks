# PEYTN PICKS cloud deployment (Render)

This project uses two Render web services: a Next.js frontend and a FastAPI backend. The API stores SQLite data on a 1 GB persistent disk mounted at `/var/data`. The blueprint uses paid Starter instances so the services do not spin down; verify the current price in Render before approving deployment.

## Deploy
1. Create a private GitHub repository and upload the contents of this `peytn-picks` folder to the repository root (the `render.yaml` file must be at the root).
2. In Render, choose **New → Blueprint**, connect that GitHub repository, and review the two services and persistent disk in `render.yaml`.
3. Review the displayed monthly costs before clicking Apply. The blueprint uses paid Starter services and a 1 GB disk; it is not a free deployment.
4. After deployment, open `https://peytn-picks-web.onrender.com`. Check `https://peytn-picks-api.onrender.com/health` for `ok: true`.
5. If Render assigns a different API hostname, update the frontend service environment variable `PEYTNPICKS_API_URL` to the actual API service URL and redeploy the frontend.

## Important data note
The hosted SQLite database starts fresh unless an existing database file is deliberately copied into the persistent disk. Do not overwrite or delete your local project/database. The local `peytn_picks.db` file was not included in the uploaded project archive.

## Local development
`next.config.mjs` defaults to `http://127.0.0.1:8000` when `PEYTNPICKS_API_URL` is not set, so the existing local workflow remains supported.

## Limits
This is a first cloud deployment, not a production audit. The app remains paper research only; there is no live order placement, account authentication, or user data isolation. Do not collect payments or expose private data until authentication, authorization, database migration/backup, monitoring, and security review are implemented.
