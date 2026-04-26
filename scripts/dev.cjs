/**
 * From `backend/`: `npm run dev` → FastAPI (uvicorn) on 127.0.0.1:8000
 */
const { spawn } = require("child_process");
const fs = require("fs");
const path = require("path");

const isWin = process.platform === "win32";
const backendDir = path.join(__dirname, "..");
const venvDir = path.join(backendDir, ".venv");
const winPy = path.join(venvDir, "Scripts", "python.exe");
const nixPy = [path.join(venvDir, "bin", "python3"), path.join(venvDir, "bin", "python")].find(
  (p) => fs.existsSync(p)
);
const python = isWin ? winPy : nixPy;

if (!python || !fs.existsSync(python)) {
  console.error(
    `Missing venv at ${isWin ? winPy : nixPy ?? "..."}\n` +
      "From backend: python -m venv .venv  then  pip install -e .  or pip install -r requirements.txt (see project setup)."
  );
  process.exit(1);
}

const child = spawn(
  python,
  ["-m", "uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--reload"],
  {
    cwd: backendDir,
    stdio: "inherit",
    env: { ...process.env, PYTHONUNBUFFERED: "1" }
  }
);
child.on("exit", (code) => {
  process.exit(code ?? 1);
});
