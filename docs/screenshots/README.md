# Console screenshots

```bash
cd web && npm run build && npx vite preview --port 4317 --strictPort &
python3 shot.py   # Playwright: full page at 1320 px wide, then each section by id
```

The script opens `http://localhost:4317/`, waits for the timeline reveal to finish and saves `overview.png` plus
`agent.png`, `privacy.png`, `questions.png`, `ablations.png` and `claims.png`.
