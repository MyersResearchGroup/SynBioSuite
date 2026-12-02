
import {Text, Group, Menu} from '@mantine/core'
import {useDispatch} from "react-redux";
import { useState } from 'react'
import axios from 'axios';
import { useLocalStorage } from '@mantine/hooks';
import { cleanNotifications, showNotification } from '@mantine/notifications';
import commands from '../../../commands.js';
import panelsSlice from '../../../redux/slices/panelsSlice'
const { actions } = panelsSlice
import { openUnifiedModal } from '../../../redux/slices/modalSlice';
import { MODAL_TYPES } from '../../../modules/unified_modal/unifiedModal';
import { FiDatabase, FiLogIn, FiLogOut } from "react-icons/fi";


/**
 * Helper Component for AddRegistry.jsx. Responsible for rendering individual items, opening a new panel, 
 * and adding a delete functionality to each item.
 */
export default function ListRegistries({registry, defaultRegistry, onConfirmDelete, isSynBioHub = false, showAuthStatus = false, isSelected = false, isLoggedIn = false}){
    const dispatch = useDispatch()
    const [contextMenuOpen, setContextMenuOpen] = useState(false)
    const [registryToDelete, setRegistryToDelete] = useState('')
    const storageKey = isSynBioHub ? 'SynbioHub' : 'Flapjack'
    const [instances, setInstances] = useLocalStorage({ key: storageKey, defaultValue: [] })
    const instance = instances.find(item => item.registryURL === registry)
    const loggedIn = Boolean(instance?.authtoken)
    
    // Open up the panel
    const onDoubleClick = () => {
        dispatch(actions.openPanel({
            id: registry,
            type: "synbio.panel-type.synbiohub",
        }));
    }
    
    // right click handler, opens up delete option
    const handleRightClick = (event) => {
        event.preventDefault()
        setRegistryToDelete(registry)
        setContextMenuOpen(true)
    }
    
    // command list
    const contextMenuCommands = [
        commands.FileDelete
    ]

    const handleLogin = () => {
        const modalType = isSynBioHub ? MODAL_TYPES.SBH_LOGIN : MODAL_TYPES.FJ_LOGIN
        const addRegistryModal = isSynBioHub ? MODAL_TYPES.ADD_SBH_REPO : MODAL_TYPES.ADD_FJ_REPO

        dispatch(openUnifiedModal({
            modalType,
            allowedModals: [modalType, addRegistryModal],
            props: isSynBioHub
                ? { selectedRepo: registry }
                : { selectedRepo: registry, selectedFJRepo: registry },
        }))
    }

    const handleLogout = async () => {
        const clearStoredCredentials = () => {
            setInstances(current => current.map(item => item.registryURL === registry
                ? {
                    ...item,
                    email: '',
                    authtoken: '',
                    username: '',
                    ...(isSynBioHub
                        ? { name: '', affiliation: '' }
                        : { refresh: '' }),
                }
                : item
            ))
        }

        if (isSynBioHub && instance?.authtoken) {
            try {
                await axios.post(`${instance.registryAPI || registry}/logout`, null, {
                    headers: {
                        Accept: 'text/plain; charset=UTF-8',
                        'X-authorization': instance.authtoken,
                    },
                })
            } catch (error) {
                clearStoredCredentials()
                cleanNotifications()
                showNotification({
                    title: 'Logout Failed',
                    message: 'Unable to log out from SynBioHub. Stored credentials have been cleared.',
                    color: 'red',
                })
                console.error('SynBioHub logout failed:', error)
                return
            }
        }

        clearStoredCredentials()
        cleanNotifications()
        showNotification({
            title: 'Logout Successful',
            message: `You have successfully logged out of the ${isSynBioHub ? 'SynBioHub' : 'Flapjack'} repository.`,
            color: 'green',
        })
    }

    return(
        <Menu
            shadow="md"
            width={200}
            trigger=""
            opened={contextMenuOpen}
            onChange={setContextMenuOpen}
            withArrow={true}
            styles={menuStyles}
        >
            <Menu.Target>
                <Group
                    sx={(theme) => ({
                        ...groupStyle(theme),
                        ...(showAuthStatus && {
                            color: theme.colors[isLoggedIn ? 'green' : 'red'][isSelected ? 8 : 4],
                        }),
                    })}
                    onDoubleClick={onDoubleClick}
                    onContextMenu={handleRightClick}
                    >
                        <FiDatabase/>
                        <Text size='sm' sx={textStyle}>{registry.startsWith('https://') ? registry.slice(8) : registry}</Text>
                </Group>
            </Menu.Target>
            
            <Menu.Dropdown>
            <Menu.Item
                icon={loggedIn ? <FiLogOut /> : <FiLogIn />}
                onClick={loggedIn ? handleLogout : handleLogin}
            >
                {loggedIn ? 'Log Out' : 'Log In'}
            </Menu.Item>
            {contextMenuCommands.map(cmd =>
            <Menu.Item
                key={cmd.id}
                color={cmd.color}
                icon={cmd.icon}
                onClick={() => onConfirmDelete(registryToDelete)}
            >
                {cmd.shortTitle}
            </Menu.Item>
            )}
            </Menu.Dropdown>
        
        </Menu>
    )
}

const groupStyle = theme => ({
    padding: '3px 0 3px 8px',
    borderRadius: 3,
    cursor: 'grab',
    flexWrap: 'nowrap',
    '&:hover': {
        backgroundColor: theme.colors.dark[5]
    }
})

const textStyle = theme => ({
    flexGrow: 1,
    overflow: 'hidden',
    textOverflow: 'ellipsis',
    whiteSpace: 'nowrap',
    userSelect: 'none'
})



const menuStyles = theme => ({
    dropdown: {
        backgroundColor: theme.colors.dark[5]
    }
})