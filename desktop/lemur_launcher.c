/*
  WHAT THIS FILE DOES:
  The tiny program inside Lemur.app (Contents/MacOS/Lemur). It starts Lemur's
  Python launcher (desktop/launcher.py) and waits for it to finish.

  Why not just a shell script? macOS 26 hides menu-bar icons from apps whose
  program is a script: it can't tell which app the icon belongs to, so Lemur
  never appeared in System Settings → Menu Bar. A real compiled program keeps
  Lemur's identity, so its icon shows up.

  make_app.sh compiles this with the paths filled in (PYTHON, LAUNCHER).
*/
#include <signal.h>
#include <stdio.h>
#include <spawn.h>
#include <stdlib.h>
#include <sys/wait.h>
#include <unistd.h>

extern char **environ;
static pid_t child = 0;

static void pass_on(int sig) {  /* "Quit" from macOS: hand it to Lemur so it shuts down cleanly */
    if (child > 0) kill(child, sig);
}

int main(void) {
    /* Apps opened from Finder don't get your Terminal's settings, so set PATH here. */
    const char *home = getenv("HOME");
    static char path[2048];
    snprintf(path, sizeof path,
             "%s/.local/bin:/usr/local/bin:/opt/homebrew/bin:/usr/bin:/bin:/usr/sbin:/sbin",
             home ? home : "");
    setenv("PATH", path, 1);

    signal(SIGTERM, pass_on);
    signal(SIGINT, pass_on);
    signal(SIGHUP, pass_on);

    char *argv[] = {"Lemur", LAUNCHER, NULL};
    if (posix_spawn(&child, PYTHON, NULL, NULL, argv, environ) != 0) return 1;

    int status = 0;
    while (waitpid(child, &status, 0) < 0) { /* interrupted by a signal: keep waiting */ }
    return WIFEXITED(status) ? WEXITSTATUS(status) : 1;
}
