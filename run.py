import sys
if __name__=='__main__':
    if '--native-backend' in sys.argv:
        from frameshelf.native_backend import main
        main()
    elif '--desktop-check' in sys.argv:
        from frameshelf.desktop import smoke_check
        smoke_check()
    elif '--atlas-worker' in sys.argv:
        from frameshelf.indexed_preview import run
        run(persistent='--persistent' in sys.argv)
    elif any(flag in sys.argv for flag in ('--serve','--resolve-snapshot','--resolve-pool','--resolve-range','--resolve-locate')):
        # Old helper/login invocations must not revive the editor integration.
        sys.exit(0)
    else:
        from frameshelf.desktop import main
        main()
