# gdrivectl

Outil CLI pour Linux qui permet de monter et gérer plusieurs Google Drive comme des disques, en s'appuyant sur `rclone` et des services `systemd --user` pour l'auto-montage.

## Fonctionnalites

- Gestion multi-drive (perso, pro, etc.)
- Setup en une commande (OAuth Google + config + montage)
- Montage / demontage manuel
- Statut des montages
- Auto-montage au login via `systemd --user`
- Configuration locale simple (`~/.config/gdrivectl/mounts.json`)

## Prerequis

1. `rclone` installe
2. Linux avec FUSE (`fusermount` ou `fusermount3`)
3. `systemd` (pour l'auto-montage)

### Installation rapide de rclone (exemple Debian/Ubuntu)

```bash
sudo apt update
sudo apt install -y rclone fuse3
```

Le remote `rclone` Google Drive peut etre cree automatiquement via `gdrivectl setup`.

## Installation de la lib Python

Depuis ce dossier :

```bash
python3 -m pip install .
```

Pour un mode editable (dev) :

```bash
python3 -m pip install -e .
```

Le binaire `gdrivectl` sera installe dans votre environnement Python.

## Utilisation

Verifier l'environnement :

```bash
gdrivectl doctor
```

### Setup en une seule commande (recommande)

Cette commande :
- cree le remote `rclone` Google Drive (OAuth)
- affiche directement le lien de connexion Google dans le terminal
- enregistre le montage dans `gdrivectl`
- monte le drive tout de suite

```bash
gdrivectl setup perso
```

Par defaut :
- remote `rclone` = `gdrive_perso`
- point de montage = `~/Drives/perso`

Exemple avec auto-montage au login :

```bash
gdrivectl setup perso --install-service
```

Exemple avec nom de remote et dossier custom :

```bash
gdrivectl setup pro \
  --remote-name gdrive_work \
  --mount-point ~/Drives/work
```

Ajouter un drive :

```bash
gdrivectl add work \
  --remote gdrive_work: \
  --mount-point ~/Drives/work
```

Monter / demonter :

```bash
gdrivectl mount work
gdrivectl umount work
```

Lister / statut :

```bash
gdrivectl list
gdrivectl status
gdrivectl status work
```

## Auto-montage au login (systemd --user)

Installer le service pour un drive :

```bash
gdrivectl service install work --enable
```

Demarrer immediatement :

```bash
gdrivectl service start work
```

Pour que les services utilisateur puissent demarrer meme sans session graphique active, vous pouvez activer le linger (optionnel) :

```bash
sudo loginctl enable-linger "$USER"
```

## Exemples utiles

Drive en lecture seule :

```bash
gdrivectl add archive \
  --remote gdrive_archive: \
  --mount-point ~/Drives/archive \
  --read-only
```

Ajouter des options `rclone mount` supplementaires (repeatable) :

```bash
gdrivectl add shared \
  --remote gdrive_shared: \
  --mount-point ~/Drives/shared \
  --extra-arg=--drive-shared-with-me \
  --extra-arg=--dir-cache-time=72h
```

## Notes

- `gdrivectl setup` utilise `rclone config create` pour configurer OAuth Google Drive (lien affiche dans le terminal).
- `--allow-other` peut necessiter `user_allow_other` dans `/etc/fuse.conf`.
- Le service `systemd` genere utilise ce script directement (`ExecStart`/`ExecStop`).
