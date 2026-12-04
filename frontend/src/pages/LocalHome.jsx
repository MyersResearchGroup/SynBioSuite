import Activities from '../components/activities/Activities';
import Panels from '../components/panels/Panels';
import BrowserCompatibilityCatch from '../components/BrowserCompatibilityCatch';
import { useSelector } from 'react-redux';
import UnifiedModal from '../modules/unified_modal/unifiedModal';

export default function LocalHome() {
    const unifiedModalOpen = useSelector((state) => state.modal.unifiedModalOpen);
    const unifiedModalType = useSelector((state) => state.modal.unifiedModalType);
    const unifiedModalAllowed = useSelector((state) => state.modal.unifiedModalAllowed);
    const unifiedModalProps = useSelector((state) => state.modal.unifiedModalProps);
    const unifiedModalCallback = useSelector((state) => state.modal.unifiedModalCallback);
    
    return (
        <>
            <Activities />
            <Panels />
            <BrowserCompatibilityCatch />
            <UnifiedModal
                opened={unifiedModalOpen}
                initialModal={unifiedModalType}
                allowedModals={unifiedModalAllowed}
                onComplete={unifiedModalCallback}
                modalProps={unifiedModalProps}
            />
        </>
    );
}