import { useCreateFile, useFiles, createFileInDirectory, writeToFileHandle } from '../../../redux/hooks/workingDirectoryHooks'
import { useDispatch } from 'react-redux'
import axios from 'axios'
import CreateNewButton from "./CreateNewButton"
import { Accordion, Group, ScrollArea, Text, Title} from '@mantine/core'
import { AiOutlineLink } from 'react-icons/ai'
import { ObjectTypes, BLANK_SBML } from '../../../objectTypes'
import ExplorerListItem from './ExplorerListItem'
import ImportFile from './ImportFile'
import { useEffect, useState} from 'react'
import Registries from './Registries.jsx'
import { useWorkingDirectory } from '../../../redux/hooks/workingDirectoryHooks'
import DownloadMetadata from './DownloadMetadata.jsx'
import OpenSeqImproveButton from './OpenSeqImproveButton.jsx'
import useUnifiedModal from '../../../redux/hooks/useUnifiedModal.js'
import { useOpenPanel } from '../../../redux/hooks/panelsHooks'
import { readStudy } from "../../../modules/util";
import { useLocalStorage } from '@mantine/hooks';
import { createWorkflowJSON } from './createWorkflowJSON.js';
import { TbLinkPlus, TbChevronRight, TbChevronDown } from 'react-icons/tb'

export default function ExplorerList({workDir, objectTypesToList}) {

    // grab file handles
    const files = useFiles()

    const filteredFiles = files.filter(file =>
        objectTypesToList.includes(file.objectType)
    )

    const { workflows } = useUnifiedModal()

    const [importedFile, setImportedFile] = useState(null)
    const [folderCollectionUri, setFolderCollectionUri] = useState(null)
    const [studyRegistryURL, setStudyRegistryURL] = useState(null)
    const [studyFlapjackRegistryURL, setStudyFlapjackRegistryURL] = useState(null)
    const [dataSBH] = useLocalStorage({ key: "SynbioHub", defaultValue: [] });
    const [dataFJ] = useLocalStorage({ key: "Flapjack", defaultValue: [] });

    // Add state for sections (ie. are they expanded or collapsed) so that they don't automatically reopen when the sidebar is resized
    const allSectionIds = Object.values(ObjectTypes).map(({ id }) => id)
    const [openSections, setOpenSections] = useState(allSectionIds)

    useEffect(() => {
        let cancelled = false
        setFolderCollectionUri(null)
        setStudyRegistryURL(null)
        setStudyFlapjackRegistryURL(null)

        readStudy(workDir)
            .then(study => {
                if (cancelled) return

                setStudyRegistryURL(study.registryURL || null)
                setStudyFlapjackRegistryURL(study.registryURLFJ || null)
                const uri = study.collectionUri || null
                const collectionUri = uri && study.registryPrefix && study.registryURL
                    ? uri.replace(study.registryPrefix, study.registryURL)
                    : uri
                setFolderCollectionUri(collectionUri)
            })
            .catch(() => {
                if (!cancelled) {
                    setFolderCollectionUri(null)
                    setStudyRegistryURL(null)
                    setStudyFlapjackRegistryURL(null)
                }
            })

        return () => {
            cancelled = true
        }
    }, [workDir])

    // handle directory selection
    const [workingDirectory, setWorkingDirectory] = useWorkingDirectory()

    // handle refreshing working directory
    const refreshWorkDir = () => {
            setWorkingDirectory(workDir, false)
    }

    const finalImport = (file) => {
        setImportedFile(file)
        copySelectedFile(file)
    }

    async function copySelectedFile(file) {
        if (!file) return null
        try {
            const arrayBuffer = await file.fileobj.arrayBuffer()
            const copied = new File([arrayBuffer], `copy_of_${file.name}`, { type: file.type })
            const targetDir = file.directoryHandle || workDir
            const draftHandle = await targetDir.getFileHandle(file.name, { create: true })
            const writable = await draftHandle.createWritable()
            await writable.write(arrayBuffer)
            await writable.close()
            refreshWorkDir()
            return copied
        } catch (err) {
            console.error("Error copying file:", err)
            return null
        }
    }

    async function runImportCollectionWorkflow() {
        let selectedRepo = null;
        let expectedEmail = null;
        let selectedCollectionUri = null;
        let selectedCollectionName = null;
        let selectedCollectionId = null;

        try {
            const studyData = await readStudy(workDir);
            selectedRepo = studyData.registryURL || null;
            expectedEmail = studyData.userEmail || null;
            selectedCollectionUri = studyData.collectionUri || null;
            selectedCollectionName = studyData.name || null;
            selectedCollectionId = studyData.id || null;

            const stored = JSON.parse(localStorage.getItem('SynbioHub') || '[]');
            const repoInfo = stored.find(repo => repo.registryURL === selectedRepo);
            const authToken = repoInfo?.authtoken || null;

            if (selectedRepo && selectedCollectionUri && authToken) {
                return {
                    completed: true,
                    selectedRepo,
                    authToken,
                    userInfo: { email: expectedEmail || '' },
                    collections: [{
                        uri: selectedCollectionUri,
                        name: selectedCollectionName || selectedCollectionId || selectedCollectionUri,
                        displayId: selectedCollectionId || selectedCollectionName || selectedCollectionUri,
                        selectedRepo,
                        authToken,
                    }],
                }
            }
        } catch (err) {
            console.error("Problem accessing study:", err)
            return null
        }
    }

    // handle creation
    const createFile = useCreateFile()
    const dispatch = useDispatch()
    const openPanel = useOpenPanel()

    async function createAssayWorkflowFile(fileName, modalResult) {
        const directory = await workDir.getDirectoryHandle(ObjectTypes.Metadata.subdirectory, { create: true })
        const fileHandle = await createFileInDirectory(directory, fileName + '.xdc', ObjectTypes.Metadata.id, dispatch)

        const selectedCollection = modalResult.collections?.[0]

        const workflowData = {
            activeStep: 0,
            metadata: null,
            results: null,
            plateOutput: null,
            collection: {
                uri: selectedCollection?.uri || null,
                name: selectedCollection?.name || null,
                displayId: selectedCollection?.displayId || null,
                selectedRepo: modalResult.selectedRepo || null,
                authToken: modalResult.authToken || null,
                sbh_overwrite: modalResult.sbh_overwrite ?? 0,
                completed: true,
            },
            uploads: [],
        }

        await writeToFileHandle(fileHandle, JSON.stringify(workflowData))
        openPanel(fileHandle)
    }

    const handleCreateObject = objectType => async fileName => {
        let tempDirectory;
        let modalResult = null;
        if (objectType.id === ObjectTypes.Metadata.id) {
            modalResult = await runImportCollectionWorkflow()
            if (!modalResult?.completed) {
                return
            }

            await createAssayWorkflowFile(fileName, modalResult)
            return
        }
        if(objectType.subdirectory){
            tempDirectory = await workDir.getDirectoryHandle(objectType.subdirectory, { create: true });
        }

        if (objectType.id === ObjectTypes.SBOL.id) {
            const directory = tempDirectory || workDir
            createFile(fileName + "_sbol.xml", objectType.id, directory)
            const sbmlHandle = await createFileInDirectory(directory, fileName + "_sbml.xml", ObjectTypes.SBML.id, dispatch)
            await writeToFileHandle(sbmlHandle, BLANK_SBML)
        } else {
            createFile(fileName + objectType.extension, objectType.id, tempDirectory)
        }
    }
    
    // generate DragObjects based on data
    const createListItems = (files, Icon) => files.map((file, i) =>
        <ExplorerListItem 
            fileId={file.id}
            icon={Icon && <Icon />}
            key={i}
        />
    )


    const handleLinkStudyCollection = async (selectedRepo, expectedEmail, authToken, studyUri, studyName, studyDisplayId, memberUri, collectionUri) => {
        if (!authToken || !studyUri || !memberUri) {
            return
        }
 
        try {
            const params = new URLSearchParams({ collections: studyUri })

            await axios.post(`${memberUri}/addToCollection`, params.toString(), {
                headers: {
                    'Accept': 'text/plain',
                    'Content-Type': 'application/x-www-form-urlencoded',
                    'X-authorization': authToken,
                },
            })
        } catch (err) {
            console.error('Unable to link study to collection:', err)
        }

        try {
            const response = await axios.get(`${memberUri}/metadata`, {
                headers: {
                    'X-authorization': authToken,
                },
            })
            const collectionData = {
                name: response.data[0].name,
                displayId: response.data[0].displayId,
                uri: collectionUri,
                selectedRepo: selectedRepo,
                userEmail: expectedEmail,
            }

            const initialUpload = {
                collectionName: studyName,
                collectionUri: studyUri,
                collectionDisplayId: studyDisplayId,
                uri: collectionUri,
                file: 'linked_collection',
                date: new Date().toLocaleString(undefined, { timeZoneName: 'short' }),
                selectedRepo: selectedRepo,
                userEmail: expectedEmail,
                type: 'initial',
            }
            await createWorkflowJSON(workDir, dispatch, response.data[0].displayId, 'collections', `${response.data[0].displayId}.json`, 'linked_collection', collectionData, initialUpload)
        } catch (err) {
            console.error(`Unable to fetch metadata for ${memberUri}:`, err)
        }

    }

    const handleLinkResourcesClick = async () => {
        try {
            const study = await readStudy(workDir)
            const selectedRepo = study.registryURL || null
            const expectedEmail = study.userEmail || null

            if (!selectedRepo) {
                console.warn('No SynBioHub repository is configured for this study.')
                return
            }

            workflows.browseCollections((result) => {
                const collection = result?.collections?.[0]
                if (!collection) {
                    return
                }
                const memberUri = collection.uri?.replace(study.registryPrefix, study.registryAPI)
                const currentRepo = JSON.parse(localStorage.getItem('SynbioHub') || '[]')
                    .find(repo => repo.registryURL === selectedRepo)
                const authToken = result?.authToken || currentRepo?.authtoken
                handleLinkStudyCollection(selectedRepo, expectedEmail, authToken, study.collectionUri, study.name, study.displayId, memberUri, collection.uri)
            }, {
                selectedRepo,
                expectedEmail,
                loginFirst: true,
                multiSelect: false,
                rootOnly: false,
                allowCreateCollection: false,
            })
        } catch (err) {
            console.error('Unable to open collection browser for linking resources:', err)
        }
    }

    return (
        <ScrollArea style={{ height: 'calc(100vh - 120px)'}}>
            <Title mt={10} order={6} mb={10} >
                Current Folder: {folderCollectionUri ? (
                    <a href={folderCollectionUri} target="_blank" rel="noopener noreferrer">
                        {workDir.name}
                    </a>
                ) : workDir.name}
            </Title>
            

            <Accordion
                mt={10}
                multiple
                value={openSections}
                onChange={setOpenSections}
                chevronPosition="left"
                disableChevronRotation
                styles={accordionStyles}
            >
                {
                    // create AccordionItems by object type
                    Object.values(ObjectTypes).map((objectType, i) => {
                        // grab files of current type
                        if(objectTypesToList.includes(objectType.id)){
                            const filesOfType = filteredFiles.filter(file => file.objectType == objectType.id)
                                .sort((a, b) => a.name?.localeCompare(b.name))
                            return (    
                                <Accordion.Item value={objectType.id} key={i}>
                                    <Accordion.Control
                                        chevron={openSections.includes(objectType.id) ? <TbChevronDown /> : <TbChevronRight />}
                                    >
                                        <Title order={6} sx={titleStyle} >{objectType.listTitle}</Title>
                                    </Accordion.Control>
                                    <Accordion.Panel>
                                        {objectType.id === 'synbio.object-type.collections' && (
                                            <Group
                                                sx={linkResourcesStyle}
                                                onClick={handleLinkResourcesClick}
                                            >
                                                <TbLinkPlus />
                                                <Text size='sm' sx={linkResourcesTextStyle}>Link {objectType.title}</Text>
                                            </Group>
                                        )}
                                        {objectType.createable &&
                                            <CreateNewButton
                                                onCreate={handleCreateObject(objectType)}
                                                suggestedName={`New ${objectType.title}`}
                                            >
                                                New {objectType.title}
                                            </CreateNewButton>
                                        }   
                                        {objectType.annotatable &&
                                            <OpenSeqImproveButton
                                                id={`Annotate_${objectType.title}`}
                                                name={`Annotate ${objectType.title}`}
                                                text={`Annotate ${objectType.title}`}
                                                subdirectory={objectType.subdirectory}
                                                url={objectType.iframeUrl}>
                                            </OpenSeqImproveButton>
                                        }                              
                                        {(objectType.downloadable && (!objectType.limitOne || filesOfType.length === 0)) &&
                                            <DownloadMetadata objectType={objectType}>
                                            </DownloadMetadata>
                                        }
                                        {(objectType.importable && (!objectType.limitOne || filesOfType.length === 0)) &&
                                            <ImportFile
                                            onSelect={finalImport}
                                            text={`Import ${objectType.title}`}
                                            importable={true}
                                            uploadNow={false}
                                            {...(objectType.subdirectory && {useSubdirectory: objectType.subdirectory})}>                                                                            
                                            </ImportFile>
                                        }    
                                        {(objectType.uploadable && (!objectType.limitOne || filesOfType.length === 0)) &&
                                            <ImportFile
                                            onSelect={finalImport}
                                            text={`Upload ${objectType.title}`}
                                            importable={false}
                                            uploadNow={true}
                                            {...(objectType.subdirectory && {useSubdirectory: objectType.subdirectory})}>                                                                            
                                            </ImportFile>
                                        }   
                                        {createListItems(filesOfType, objectType.icon)}
                                    {objectType.isRepository ?
                                        <Registries 
                                            typeOfRegistry={objectType.listTitle}
                                            title={objectType.title}
                                            selectedRegistry={studyRegistryURL}
                                            storedSBHRegistries={dataSBH}
                                            selectedFlapjackRegistry={studyFlapjackRegistryURL}
                                            storedFlapjackRegistries={dataFJ}
                                        /> : <></>
                                    }
                                    </Accordion.Panel>
                                </Accordion.Item>
                            )
                        }
                    })
                }
            </Accordion>
        </ScrollArea>
    )
}

const accordionStyles = theme => ({
    control: {
        padding: '4px 0',
        borderRadius: 4
    },
    content: {
        fontSize: 12,
        padding: '5px 0 10px 5px'
    }
})

const titleStyle = theme => ({
    fontWeight: 600,
    fontSize: 11,
    textTransform: 'uppercase',
})

const linkResourcesStyle = theme => ({
    padding: '3px 0 3px 8px',
    borderRadius: 3,
    cursor: 'pointer',
    color: theme.colors[theme.primaryColor][5],
    '&:hover': {
        backgroundColor: theme.colors.dark[5]
    }
})

const linkResourcesTextStyle = theme => ({
    flexGrow: 1,
    textOverflow: 'ellipsis',
    whiteSpace: 'nowrap',
    userSelect: 'none',
    color: theme.colors[theme.primaryColor][5],
    fontWeight: 500,
})
