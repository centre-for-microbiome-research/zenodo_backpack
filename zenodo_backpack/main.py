###############################################################################

__maintainer__ = "Alex Chklovski"
__email__ = "chklovski near gmail.com"

import argparse
from argparse import RawTextHelpFormatter
import sys
import os
import logging

import zenodo_backpack


def main():

    parent_parser = argparse.ArgumentParser(add_help=False)
    parent_parser.add_argument('--debug', help='output debug information', action="store_true")
    parent_parser.add_argument('--version', help='output version information and quit',  action='version', version=zenodo_backpack.__version__)
    parent_parser.add_argument('--quiet', help='only output errors', action="store_true")

    parser = argparse.ArgumentParser(parents=[parent_parser])
    subparsers = parser.add_subparsers(title="Sub-commands", dest='subparser_name', parser_class=argparse.ArgumentParser)
    subparser_name_to_parser = {}

    def new_subparser(subparsers, parser_name, parser_description):
        subpar = subparsers.add_parser(parser_name,
                                       description=parser_description,
                                       help=parser_description,
                                       formatter_class=RawTextHelpFormatter,
                                       parents=[parent_parser])
        subparser_name_to_parser[parser_name] = subpar
        return subpar

    create_description = 'Creates a zenodo_backpack archive from target directory, resulting in a .tar.gz ' \
                         'file with checksum information. The archive be uploaded to Zenodo and downloaded by zenodo_backpack in the future\n\n' \
                         'Note that a version of your data must be provided, and the SAME version must be specified in Zenodo metadata.\n\n' \
                         '\t\tExample use: zenodo_backpack create --input_directory <./INPUT_DIRECTORY> --data_version <VERSION> --output_file <./ARCHIVE.tar.gz> '

    download_description = 'Given a DOI, downloads file from Zenodo and extracts it to output_directory. ' \
                           'Must point to a DOI containing a zenodo_backpack-created archive.\n\n' \
                           '\t\tExample use: zenodo_backpack download --doi <DOI> --output_directory <OUTPUT_DIRECTORY> --bar'


    create_parser = new_subparser(subparsers, 'create', create_description)

    create_arguments = create_parser.add_argument_group('required arguments')

    create_arguments.add_argument('--input_directory', '--input-directory', '-i', help="Path to folder to be archived.", required=True)
    create_arguments.add_argument('--output_file', '--output-file', '-o', help="Path to output file in the format *.tar.gz or *.tar.zst", required=True)
    create_arguments.add_argument('--data_version', '--data-version', help="Version of data to be archived. Must correspond to version specified in Zenodo metadata.", required=True)

    create_arguments = create_parser.add_argument_group('additional arguments')
    create_arguments.add_argument('--force', action='store_true', help='Overwrite output file if exists [default: do not overwrite]', default=False)
    create_arguments.add_argument('--compression', choices=zenodo_backpack.COMPRESSION_TYPES, default=None,
                                  help='Compression to use [default: zstd if output file ends in .tar.zst, otherwise gzip]')
    create_arguments.add_argument('--compression_level', '--compression-level', type=int, default=None,
                                  help='Compression level. gzip: 0-9 [default 9], zstd: 1-22 [default 3]')


    download_parser = new_subparser(subparsers, 'download', download_description)

    download_arguments = download_parser.add_argument_group('required arguments')

    download_arguments.add_argument('--doi', help="DOI of Zenodo record.", required=True)
    download_arguments.add_argument('--output_directory', '--output-directory', '-o', help="Location to which Zenodo archive is to be downloaded.", required=True)


    download_arguments = download_parser.add_argument_group('additional arguments')
    download_arguments.add_argument('--bar', help="Show graphical progress bar for download. Default: [do not show]",
                                  action='store_true', default=False)

    download_arguments.add_argument('--no_check_version', '--no-check-version', help="Do not verify version specified in CONTENTS.json in archive matches official Zenodo record. Default: [Verify]",
                                  action='store_true', default=False)
    download_arguments.add_argument('--version_of_data', '--version-of-data', help="Download this version of the data [default: newest version]",
                                  default=None)
    download_arguments.add_argument('--no_mirrors', '--no-mirrors', help="Download only from Zenodo, ignoring mirrors listed in the Zenodo record. Default: [try mirrors first]",
                                  action='store_true', default=False)


    check_mirrors_description = 'Check that mirrors serve exactly the file in a Zenodo record (same size and md5sum).\n\n' \
        'Mirrors are listed in a Zenodo record as related identifiers with relation "Is identical to" and the mirror URL.\n' \
        'With --mirror, check candidate URLs before adding them to the record. Without, check the mirrors already listed.\n\n' \
        '\t\tExample use: zenodo_backpack check-mirrors --doi <DOI> --mirror https://example.org/my.zb.tar.gz'
    check_mirrors_parser = new_subparser(subparsers, 'check-mirrors', check_mirrors_description)
    check_mirrors_arguments = check_mirrors_parser.add_argument_group('required arguments')
    check_mirrors_arguments.add_argument('--doi', help="DOI of Zenodo record.", required=True)
    check_mirrors_arguments = check_mirrors_parser.add_argument_group('additional arguments')
    check_mirrors_arguments.add_argument('--mirror', action='append', default=None,
                                         help="Mirror URL to check (can be given multiple times). Default: [mirrors listed in the Zenodo record]")
    check_mirrors_arguments.add_argument('--version_of_data', '--version-of-data', help="Check this version of the data [default: newest version]",
                                         default=None)
    check_mirrors_arguments.add_argument('--size_only', '--size-only', action='store_true', default=False,
                                         help="Only compare file size reported by the server, without downloading. Default: [download and compare md5sum]")
    check_mirrors_arguments.add_argument('--working_directory', '--working-directory', default=None,
                                         help="Directory to temporarily download to [default: system temporary directory]")
    check_mirrors_arguments.add_argument('--bar', help="Show graphical progress bar for download. Default: [do not show]",
                                         action='store_true', default=False)


    update_mirrors_description = 'Add or remove mirror URLs in a published Zenodo record, then republish it.\n\n' \
        'Mirrors are listed as related identifiers with relation "Is identical to" and the mirror URL. Editing a\n' \
        'published record\'s metadata does not create a new version. Mirrors being added are first checked to serve\n' \
        'exactly the file in the record (see check-mirrors), and nothing is changed if a check fails.\n\n' \
        'Requires a Zenodo personal access token with deposit:write and deposit:actions scopes, from an owner of\n' \
        'the record, given in the ${} environment variable or with --token-file.\n\n'.format(zenodo_backpack.ZENODO_TOKEN_ENV_VAR) + \
        '\t\tExample use: zenodo_backpack update-mirrors --doi <DOI> --add https://example.org/my.zb.tar.gz'
    update_mirrors_parser = new_subparser(subparsers, 'update-mirrors', update_mirrors_description)
    update_mirrors_arguments = update_mirrors_parser.add_argument_group('required arguments')
    update_mirrors_arguments.add_argument('--doi', help="DOI of Zenodo record.", required=True)
    update_mirrors_arguments = update_mirrors_parser.add_argument_group('additional arguments (at least one of --add or --remove is required)')
    update_mirrors_arguments.add_argument('--add', action='append', default=[],
                                          help="Mirror URL to add (can be given multiple times). Added after any mirrors already listed.")
    update_mirrors_arguments.add_argument('--remove', action='append', default=[],
                                          help="Mirror URL to remove (can be given multiple times).")
    update_mirrors_arguments.add_argument('--version_of_data', '--version-of-data', help="Update this version of the data [default: newest version]",
                                          default=None)
    update_mirrors_arguments.add_argument('--token_file', '--token-file', default=None,
                                          help="File containing a Zenodo personal access token [default: ${} environment variable]".format(zenodo_backpack.ZENODO_TOKEN_ENV_VAR))
    update_mirrors_arguments.add_argument('--no_check', '--no-check', action='store_true', default=False,
                                          help="Do not check added mirrors before updating the record. Default: [check]")
    update_mirrors_arguments.add_argument('--size_only', '--size-only', action='store_true', default=False,
                                          help="When checking, only compare file size reported by the server, without downloading. Default: [download and compare md5sum]")
    update_mirrors_arguments.add_argument('--dry_run', '--dry-run', action='store_true', default=False,
                                          help="Check mirrors and report what would change, without editing the record.")
    update_mirrors_arguments.add_argument('--api_url', '--api-url', default=zenodo_backpack.ZENODO_API_URL,
                                          help="Zenodo API URL, used to look up and edit the record. For the sandbox use https://sandbox.zenodo.org/api\n[default: %(default)s]")
    update_mirrors_arguments.add_argument('--working_directory', '--working-directory', default=None,
                                          help="Directory to temporarily download to when checking [default: system temporary directory]")
    update_mirrors_arguments.add_argument('--bar', help="Show graphical progress bar for download. Default: [do not show]",
                                          action='store_true', default=False)


    if (len(sys.argv) == 1 or sys.argv[1] == '-h' or sys.argv[1] == '--help' or sys.argv[1] == 'help'):
        print('\n                ...::: zenodo_backpack ' + zenodo_backpack.__version__ + ' :::...''')
        print('\n\n  General usage:')
        print('    zenodo_backpack create         -> %s' % 'Creates a *.tar.gz zenodo_backpack archive from target directory')
        print('    zenodo_backpack download       -> %s' % 'Given a DOI, downloads file from Zenodo and extracts it to output_directory.')
        print('    zenodo_backpack check-mirrors  -> %s' % 'Check that mirror URLs serve exactly the file in a Zenodo record.')
        print('    zenodo_backpack update-mirrors -> %s' % 'Add or remove mirror URLs in a published Zenodo record.')
        print('\n\n  Use zenodo_backpack <command> -h for command-specific help.\n')
        sys.exit(0)

    else:
        args = parser.parse_args()

    if args.debug:
        loglevel = logging.DEBUG
    elif args.quiet:
        loglevel = logging.ERROR
    else:
        loglevel = logging.INFO

    logging.basicConfig(level=loglevel, 
        format='[%(asctime)s] %(levelname)s: %(message)s',
        datefmt='%m/%d/%Y %I:%M:%S %p')
    logging.info("Zenodo Backpack v{}".format(zenodo_backpack.__version__))

    if args.subparser_name == 'create':
        backpackCreator = zenodo_backpack.ZenodoBackpackCreator()
        backpackCreator.create(args.input_directory, args.output_file, args.data_version, args.force,
                               compression=args.compression, compression_level=args.compression_level)

    elif args.subparser_name == 'download':
        backpackDownloader = zenodo_backpack.ZenodoBackpackDownloader()
        backpackDownloader.download_and_extract(args.output_directory, args.doi, not args.no_check_version, args.bar,
                                                version=args.version_of_data, use_mirrors=not args.no_mirrors)

    elif args.subparser_name == 'check-mirrors':
        backpackDownloader = zenodo_backpack.ZenodoBackpackDownloader()
        results = backpackDownloader.check_mirrors(
            args.doi, version=args.version_of_data, mirrors=args.mirror, size_only=args.size_only,
            progress_bar=args.bar, working_directory=args.working_directory)
        for r in results:
            print('\t'.join([r.status, r.url, r.detail]))
        if not results or not all(r.ok for r in results):
            sys.exit(1)

    elif args.subparser_name == 'update-mirrors':
        if not args.add and not args.remove:
            update_mirrors_parser.error('at least one of --add or --remove is required')
        if args.token_file:
            with open(args.token_file) as f:
                token = f.read().strip()
        else:
            token = os.environ.get(zenodo_backpack.ZENODO_TOKEN_ENV_VAR)
        if not token:
            update_mirrors_parser.error('a Zenodo personal access token is required, via ${} or --token-file'.format(
                zenodo_backpack.ZENODO_TOKEN_ENV_VAR))
        updater = zenodo_backpack.ZenodoMirrorUpdater(token, api_url=args.api_url)
        mirrors = updater.update_mirrors(
            args.doi, add=args.add, remove=args.remove, version=args.version_of_data, check=not args.no_check,
            size_only=args.size_only, dry_run=args.dry_run, progress_bar=args.bar,
            working_directory=args.working_directory)
        logging.info('{} mirror(s) {}listed in the record'.format(len(mirrors), 'would be ' if args.dry_run else ''))
        for m in mirrors:
            print(m)


if __name__ == '__main__':
    main()
