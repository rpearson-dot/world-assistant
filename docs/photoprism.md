# PhotoPrism

Your own [PhotoPrism](https://www.photoprism.app) photo library, for the parts of World Assistant that want a picture. [Cards](cards.md) uses it
to open on photos of whoever's birthday it is.

## Setting it up

1. In PhotoPrism: **Settings, Account, Apps and Devices**, and make an app password for World Assistant.
2. In World Assistant: **Admin, Modules, PhotoPrism**. Save its address (as you see it in the browser, or `http://192.168.1.10:2342`) and the app
   password, then press **Test**.

A new install asks for both in its setup walk (`python -m app.setup_cli`, offered at the end of `scripts/setup.sh`), and on the Setup list. Skip them, or switch
the module off, if you have no PhotoPrism.

The address must be one the server can reach: its address on the home network is the surest.

## What it does, and does not

- It finds photos by the **names given to faces in PhotoPrism**, or by words. People nobody has named there cannot be found by name.
- Videos, and photos marked private, are left out. What the app password cannot see is not found.
- **It only reads.** Nothing in PhotoPrism is changed, and nothing is copied until you choose a photo.
- The app password stays on your server: the browser never talks to PhotoPrism, and small pictures come through World Assistant.
- Someone World Assistant does not recognise, who may look at other pages, is refused the photo library.

Written from PhotoPrism's published API (`/api/v1/photos`, `/subjects` and `/t`).
