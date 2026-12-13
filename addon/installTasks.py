# Copyright (C) 2026 Chai Chaimee
# Licensed under GNU General Public License. See COPYING.txt for details.


def onUninstall():
	"""Nothing is removed: the downloaded libraries, models, settings.json and dictionary.txt stay in
	userConfig\\ChaiChaimee\\ThaiOCRPerfectMaker so a reinstall does not download or lose anything. The next start only
	checks that every library is present and importable, and downloads just what is missing or damaged."""
	return
