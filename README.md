# gdrivectl

Outil CLI pour Linux qui permet de monter et gérer plusieurs Google Drive comme des disques, en s'appuyant sur `rclone` et des services `systemd --user` pour l'auto-montage.

## Fonctionnalites

- Gestion multi-drive (perso, pro, etc.)
- Montage / demontage manuel
- Statut des montages
- Auto-montage au login via `systemd --user`
- Configuration locale simple (`~/.config/gdrivectl/mounts.json`)

## Prerequis

1. `rclone` installe
2. Un remote Google Drive configure dans `rclone`
3. Linux avec FUSE (`fusermount` ou `fusermount3`)
4. `systemd` (pour l'auto-montage)

### Installation rapide de rclone (exemple Debian/Ubuntu)

```bash
sudo apt update
sudo apt install -y rclone fuse3
```

Configurer ensuite Google Drive dans `rclone` :

```bash
rclone config
```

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

- Le script ne configure pas OAuth Google lui-meme : il s'appuie sur les remotes `rclone` existants.
- `--allow-other` peut necessiter `user_allow_other` dans `/etc/fuse.conf`.
- Le service `systemd` genere utilise ce script directement (`ExecStart`/`ExecStop`).
