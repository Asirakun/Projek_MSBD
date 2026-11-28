const fs = require('node:fs');

module.exports = async () => {
  const file = process.env.BROWSER_TEST_PID_FILE;
  if (!file || !fs.existsSync(file)) return;
  const owned = JSON.parse(fs.readFileSync(file, 'utf8'));
  if (owned.run !== process.env.BROWSER_TEST_RUN || !Number.isInteger(owned.pid) || owned.pid <= 0) {
    throw new Error('Invalid browser test server identity');
  }
  try { process.kill(owned.pid, 'SIGTERM'); }
  catch (error) { if (error.code !== 'ESRCH') throw error; }
};
