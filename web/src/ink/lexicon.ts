// Vocabulaire qui aide à relire l'écriture manuscrite.
//
// Le reconnaisseur propose pour chaque lettre plusieurs candidats ; un mot du vocabulaire
// proche de ce qui a été tracé est préféré à une suite de lettres sans sens. Le vocabulaire
// réunit les mots courants en français et en anglais, ceux des interventions informatiques,
// et, au moment de l'analyse, les mots déjà présents dans l'intervention (titres des tâches,
// check-lists, noms des intervenants).

const FR = `
de la le les des un une du et à au aux en dans par pour sur sous avec sans entre vers chez avant après pendant depuis
ce cet cette ces mon ma mes ton ta tes son sa ses notre nos votre vos leur leurs qui que quoi dont où quand comment
il elle ils elles on nous vous je tu me te se lui y ne pas plus moins très bien mal tout tous toute toutes autre autres
est sont être avoir a ont fait faire faut doit peut va vont aller prendre mettre voir dire donner trouver passer rester
oui non si alors donc mais ou ni car puis enfin ensuite déjà encore aussi toujours jamais souvent ici là
jour jours semaine semaines mois année heure heures minute minutes matin soir nuit midi lundi mardi mercredi jeudi
vendredi samedi dimanche janvier février mars avril mai juin juillet août septembre octobre novembre décembre
idée idées pensée note notes plan plans projet projets objectif objectifs étape étapes phase phases tâche tâches
liste listes tableau tableaux colonne colonnes ligne lignes texte titre schéma carte branche branches lien liens
début fin suite total reste nombre date dates délai délais priorité urgent important critique risque risques
équipe équipes client clients utilisateur utilisateurs personne personnes chef responsable technicien techniciens
réunion réunions validation valider vérifier vérification contrôle contrôles test tests tester recette livrable livrables
préparation préparer installation installer configuration configurer migration migrer bascule basculer sauvegarde
sauvegardes sauvegarder restauration restaurer retour arrière arrêt arrêter démarrage démarrer redémarrer
redémarrage mise jour mises niveau inventaire audit analyse analyser documentation document documents rapport
rapports compte comptes accès droits mot passe sécurité réseau réseaux serveur serveurs poste postes
commutateur commutateurs routeur routeurs pare-feu baie baies salle site sites bâtiment étage bureau bureaux
câble câbles câblage brassage prise prises adresse adresses adressage plage passerelle masque nom domaine
messagerie impression imprimante imprimantes téléphonie téléphone stockage disque disques sauvegarde virtualisation
machine machines virtuelle virtuelles hôte hôtes base bases données application applications logiciel logiciels
licence licences annuaire supervision alerte alertes ticket tickets incident incidents changement changements
fenêtre maintenance coupure planning chronologie jalon jalons livraison achat commande devis budget coût coûts
nouveau nouvelle nouveaux nouvelles ancien ancienne anciens anciennes premier première dernier dernière prochain
prochaine grand grande petit petite haut bas gauche droite centre entrée sortie interne externe local distant
principal secondaire actif passif ouvert fermé prêt terminé fait reporté bloqué attente cours faire
`;

const EN = `
the a an of and or to in on at by for with from into over under about after before during without between
is are be been was were has have had do does did will would can could should must may might not no yes
this that these those it its we you they he she i me my our your their his her them us
all any each every some more most less other new old first last next main good great big small high low
day days week weeks month year hour hours today tomorrow monday tuesday wednesday thursday friday saturday sunday
idea ideas note notes plan plans project projects goal goals step steps phase phases task tasks list lists table
tables column columns row rows text title chart map branch branches link links start end total date dates deadline
priority urgent important critical risk risks team teams client customer customers user users people owner lead
meeting meetings review check checks checklist test tests testing acceptance deliverable deliverables done todo
prepare preparation install installation setup config configuration configure migrate migration cutover switch
backup backups restore rollback shutdown stop start restart reboot update upgrade patch inventory audit analysis
document documents documentation report reports account accounts access rights password security network networks
server servers workstation workstations laptop laptops router routers firewall firewalls rack racks room site
building floor office cable cables cabling patch port ports address addresses range gateway mask subnet domain
mail email print printer printers phone storage disk disks virtual machine machines host hosts database
databases application applications software license licenses directory monitoring alert alerts ticket tickets
incident incidents change changes window maintenance outage schedule timeline milestone milestones delivery
purchase order quote budget cost costs ready blocked waiting progress
`;

const IT = `
IP IPv4 IPv6 DNS DHCP NTP VLAN VLANs VPN LAN WAN WiFi Wi-Fi SSID AP WLAN NAT ACL QoS BGP OSPF STP LACP MPLS SD-WAN
VM VMs ESXi vCenter Hyper-V Proxmox Veeam NAS SAN iSCSI RAID SSD HDD CPU RAM OS
AD LDAP LDAPS RADIUS TACACS SSO MFA 2FA OTP TOTP SAML OIDC PKI SSL TLS HTTPS HTTP SSH RDP SMB NFS FTP SFTP SNMP SMTP
Windows Linux Debian Ubuntu RedHat Rocky Alma macOS Office Exchange Microsoft Teams Azure AWS Cisco Fortinet FortiGate
Palo Alto Juniper Aruba HP HPE Dell Lenovo Synology Zabbix Centreon GLPI PostgreSQL MySQL Oracle SQL Apache Nginx
switch switchs core cœur coeur distribution accès PoE SFP fibre cuivre uplink trunk spanning DMZ proxy
re-IP reip CAB RFC DAT DEX PV GO NOGO Go No-Go J-1 J0 J+1 KPI SLA ITIL
`;

/** Mots du vocabulaire de base, sans doublon, tels qu'ils s'écrivent. */
export const BASE_WORDS: string[] = [...new Set(`${FR} ${EN} ${IT}`.split(/\s+/).filter(Boolean))];

/** Forme de comparaison : minuscules, sans accents. */
export function fold(s: string): string {
  return s.normalize("NFD").replace(/[̀-ͯ]/g, "").toLowerCase();
}

/** Mots tirés de textes (titres, check-lists…), à ajouter au vocabulaire. */
export function wordsOf(texts: readonly string[]): string[] {
  const out = new Set<string>();
  for (const t of texts) {
    for (const w of t.split(/[\s,;:()[\]{}"«»!?]+/)) {
      const k = w.replace(/^[.'’-]+|[.'’-]+$/g, "");
      if (k.length >= 2 && k.length <= 30 && !/^\d+([.,]\d+)*$/.test(k)) out.add(k);
    }
  }
  return [...out];
}

export interface Lexicon { words: string[]; byLength: Map<number, string[]> }

export function lexicon(extra: readonly string[] = []): Lexicon {
  const words = [...new Set([...extra, ...BASE_WORDS])];
  const byLength = new Map<number, string[]>();
  for (const w of words) {
    const l = [...w].length;
    if (!byLength.has(l)) byLength.set(l, []);
    byLength.get(l)!.push(w);
  }
  return { words, byLength };
}
