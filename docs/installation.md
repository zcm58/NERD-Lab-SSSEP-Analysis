# Install on Windows

Set up each extracted or cloned copy once. You need an internet connection.

1. **Install Python 3.13.** Open the official
   [Python downloads page](https://www.python.org/downloads/windows/). Choose a
   Python 3.13 **Windows installer (64-bit)**. Run it and select **Add
   python.exe to PATH** if shown.

2. **Install PyCharm.** [Download PyCharm](https://www.jetbrains.com/pycharm/download/)
   and run its installer. The free version is sufficient.

3. **Get the project.** On the
   [repository page](https://github.com/zcm58/NERD-Lab-SSSEP-Analysis), select
   **Code > Download ZIP**, then extract it. If the page is unavailable, ask
   the lab for access.

4. **Run setup.** Close PyCharm if it is open. Double-click
   **Setup Windows.cmd** in the project folder. It creates `.venv`, installs
   the pinned requirements, and prepares the **SSSEP** PyCharm run configuration.
   Wait for setup to finish before opening the project.

5. **Run SSSEP.** In PyCharm, select **Open** and choose the folder containing
   `README.md`. Select **SSSEP** in the run configuration list and click
   **Run**. You can also right-click `main.py` and select **Run** when the
   project interpreter is set to the SSSEP environment.

If PyCharm asks for the interpreter, select the existing
`.venv\Scripts\python.exe` inside the project folder.

[User guide](user-guide.md) | [Help](troubleshooting.md) | [Home](../README.md)
